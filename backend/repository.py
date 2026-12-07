"""DynamoDB single-table access.

Keys (one partition per owner, so a caller can only ever reach their own items):
  product   PK = OWNER#<sub>   SK = PRODUCT#<product_id>
  movement  PK = OWNER#<sub>   SK = MOVE#<product_id>#<timestamp>#<movement_id>

Stock changes use an optimistic lock: the product is updated only if its stock is still the value the
new stock was computed from, in the same transaction as the movement record. Two sales at once cannot
oversell, and every stock level has exactly one movement behind it.
"""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from models import (
    ConflictError,
    NewProduct,
    NotFoundError,
    ValidationError,
    new_id,
    now_iso,
)
from utils import get_env, get_env_int

MAX_ATTEMPTS = 4
_BATCH = 25


def _s(value: str) -> dict[str, str]:
    return {"S": value}


def _n(value: int | Decimal) -> dict[str, str]:
    return {"N": str(value)}


def _plain(item: dict[str, Any]) -> dict[str, Any]:
    """Low-level DynamoDB item to plain Python (S, N and BOOL only)."""
    out: dict[str, Any] = {}
    for key, typed in item.items():
        if "S" in typed:
            out[key] = typed["S"]
        elif "N" in typed:
            number = Decimal(typed["N"])
            out[key] = int(number) if number == number.to_integral_value() else float(number)
        elif "BOOL" in typed:
            out[key] = typed["BOOL"]
    return out


def _product_view(item: dict[str, Any]) -> dict[str, Any]:
    plain = _plain(item)
    return {
        "product_id": plain["product_id"],
        "name": plain["name"],
        "category": plain["category"],
        "price": plain["price"],
        "current_stock": plain["current_stock"],
        "low_stock_threshold": plain["low_stock_threshold"],
        "created_at": plain["created_at"],
        "updated_at": plain["updated_at"],
    }


def _movement_view(item: dict[str, Any]) -> dict[str, Any]:
    plain = _plain(item)
    return {
        "movement_id": plain["movement_id"],
        "product_id": plain["product_id"],
        "change_type": plain["change_type"],
        "quantity": plain["quantity"],
        "resulting_stock": plain["resulting_stock"],
        "timestamp": plain["timestamp"],
    }


class InventoryRepository:
    def __init__(self, client: Any | None = None, table_name: str | None = None) -> None:
        if client is None:
            import boto3

            client = boto3.client("dynamodb")
        self.client = client
        self.table = table_name or get_env("TABLE_NAME")
        self.max_products = get_env_int("MAX_PRODUCTS", 500)
        self.retention_days = get_env_int("MOVEMENT_RETENTION_DAYS", 730)

    @staticmethod
    def _pk(owner: str) -> dict[str, str]:
        return _s(f"OWNER#{owner}")

    def _key(self, owner: str, product_id: str) -> dict[str, Any]:
        return {"PK": self._pk(owner), "SK": _s(f"PRODUCT#{product_id}")}

    # ------------------------------------------------------------------ products
    def create_product(self, owner: str, new: NewProduct) -> dict[str, Any]:
        if self.count_products(owner) >= self.max_products:
            raise ValidationError(f"A shop can hold at most {self.max_products} products.")
        product_id, stamp = new_id(), now_iso()
        item = {
            **self._key(owner, product_id),
            "entity": _s("PRODUCT"),
            "product_id": _s(product_id),
            "name": _s(new.name),
            "category": _s(new.category),
            "price": _n(new.price),
            "current_stock": _n(new.starting_stock),
            "low_stock_threshold": _n(new.low_stock_threshold),
            "created_at": _s(stamp),
            "updated_at": _s(stamp),
        }
        if new.starting_stock > 0:
            # Product and its opening movement are written together
            movement = self._movement_item(owner, product_id, "restock", new.starting_stock, new.starting_stock)
            self.client.transact_write_items(
                TransactItems=[
                    {"Put": {"TableName": self.table, "Item": item, "ConditionExpression": "attribute_not_exists(PK)"}},
                    {"Put": {"TableName": self.table, "Item": movement}},
                ]
            )
        else:
            self.client.put_item(TableName=self.table, Item=item, ConditionExpression="attribute_not_exists(PK)")
        return _product_view(item)

    def count_products(self, owner: str) -> int:
        total, token = 0, None
        while True:
            kwargs: dict[str, Any] = {
                "TableName": self.table,
                "KeyConditionExpression": "PK = :pk AND begins_with(SK, :p)",
                "ExpressionAttributeValues": {":pk": self._pk(owner), ":p": _s("PRODUCT#")},
                "Select": "COUNT",
            }
            if token:
                kwargs["ExclusiveStartKey"] = token
            page = self.client.query(**kwargs)
            total += int(page.get("Count", 0))
            token = page.get("LastEvaluatedKey")
            if not token:
                return total

    def list_products(self, owner: str, search: str | None = None) -> list[dict[str, Any]]:
        products, token = [], None
        while True:
            kwargs: dict[str, Any] = {
                "TableName": self.table,
                "KeyConditionExpression": "PK = :pk AND begins_with(SK, :p)",
                "ExpressionAttributeValues": {":pk": self._pk(owner), ":p": _s("PRODUCT#")},
            }
            if token:
                kwargs["ExclusiveStartKey"] = token
            page = self.client.query(**kwargs)
            products.extend(_product_view(i) for i in page.get("Items", []))
            token = page.get("LastEvaluatedKey")
            if not token:
                break
        if search:
            needle = search.lower()
            products = [p for p in products if needle in p["name"].lower() or needle in p["category"].lower()]
        return sorted(products, key=lambda p: p["name"].lower())

    def get_product(self, owner: str, product_id: str) -> dict[str, Any]:
        response = self.client.get_item(TableName=self.table, Key=self._key(owner, product_id), ConsistentRead=True)
        if "Item" not in response:
            raise NotFoundError("Product not found.")
        return _product_view(response["Item"])

    def update_product(self, owner: str, product_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        names = {"#u": "updated_at"}
        values: dict[str, Any] = {":u": _s(now_iso())}
        sets = ["#u = :u"]
        for index, (field, value) in enumerate(changes.items()):
            names[f"#f{index}"] = field
            values[f":v{index}"] = _n(value) if field in {"price", "low_stock_threshold"} else _s(value)
            sets.append(f"#f{index} = :v{index}")
        try:
            response = self.client.update_item(
                TableName=self.table,
                Key=self._key(owner, product_id),
                UpdateExpression="SET " + ", ".join(sets),
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except self.client.exceptions.ConditionalCheckFailedException as exc:
            raise NotFoundError("Product not found.") from exc
        return _product_view(response["Attributes"])

    def delete_product(self, owner: str, product_id: str) -> None:
        try:
            self.client.delete_item(
                TableName=self.table,
                Key=self._key(owner, product_id),
                ConditionExpression="attribute_exists(PK)",
            )
        except self.client.exceptions.ConditionalCheckFailedException as exc:
            raise NotFoundError("Product not found.") from exc
        self._delete_movements(owner, product_id)

    def _delete_movements(self, owner: str, product_id: str) -> None:
        token = None
        while True:
            kwargs: dict[str, Any] = {
                "TableName": self.table,
                "KeyConditionExpression": "PK = :pk AND begins_with(SK, :p)",
                "ExpressionAttributeValues": {":pk": self._pk(owner), ":p": _s(f"MOVE#{product_id}#")},
                "ProjectionExpression": "PK, SK",
            }
            if token:
                kwargs["ExclusiveStartKey"] = token
            page = self.client.query(**kwargs)
            items = page.get("Items", [])
            for start in range(0, len(items), _BATCH):
                batch = [{"DeleteRequest": {"Key": {"PK": i["PK"], "SK": i["SK"]}}} for i in items[start : start + _BATCH]]
                self.client.batch_write_item(RequestItems={self.table: batch})
            token = page.get("LastEvaluatedKey")
            if not token:
                return

    # ------------------------------------------------------------------ movements
    def _movement_item(self, owner: str, product_id: str, kind: str, quantity: int, resulting: int) -> dict[str, Any]:
        stamp, movement_id = now_iso(), new_id()
        item: dict[str, Any] = {
            "PK": self._pk(owner),
            "SK": _s(f"MOVE#{product_id}#{stamp}#{movement_id}"),
            "entity": _s("MOVEMENT"),
            "movement_id": _s(movement_id),
            "product_id": _s(product_id),
            "change_type": _s(kind),
            "quantity": _n(quantity),
            "resulting_stock": _n(resulting),
            "timestamp": _s(stamp),
        }
        if self.retention_days > 0:
            item["expiresAt"] = _n(int(time.time()) + self.retention_days * 86400)
        return item

    def record_movement(self, owner: str, product_id: str, kind: str, quantity: int) -> dict[str, Any]:
        """Apply a restock or sale. Returns the product after the change."""
        for _ in range(MAX_ATTEMPTS):
            product = self.get_product(owner, product_id)
            current = int(product["current_stock"])
            new_stock = current + quantity if kind == "restock" else current - quantity
            if new_stock < 0:
                raise ValidationError(f"Not enough stock: {current} on hand, {quantity} requested.")
            if new_stock > 1_000_000:
                raise ValidationError("Stock cannot exceed 1,000,000 units.")
            stamp = now_iso()
            try:
                self.client.transact_write_items(
                    TransactItems=[
                        {
                            "Update": {
                                "TableName": self.table,
                                "Key": self._key(owner, product_id),
                                "UpdateExpression": "SET current_stock = :new, updated_at = :u",
                                "ConditionExpression": "current_stock = :cur",
                                "ExpressionAttributeValues": {":new": _n(new_stock), ":cur": _n(current), ":u": _s(stamp)},
                            }
                        },
                        {"Put": {"TableName": self.table, "Item": self._movement_item(owner, product_id, kind, quantity, new_stock)}},
                    ]
                )
            except self.client.exceptions.TransactionCanceledException:
                continue
            return {**product, "current_stock": new_stock, "updated_at": stamp}
        raise ConflictError("The product is being changed by someone else. Try again.")

    def history(self, owner: str, product_id: str, limit: int = 100) -> list[dict[str, Any]]:
        self.get_product(owner, product_id)
        page = self.client.query(
            TableName=self.table,
            KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
            ExpressionAttributeValues={":pk": self._pk(owner), ":p": _s(f"MOVE#{product_id}#")},
            ScanIndexForward=False,
            Limit=limit,
        )
        return [_movement_view(i) for i in page.get("Items", [])]
