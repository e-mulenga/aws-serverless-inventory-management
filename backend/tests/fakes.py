"""In-memory stand-in for the DynamoDB low-level client. It supports exactly the calls and expression
strings the repository uses, and fails loudly on anything else."""
from __future__ import annotations

import copy


class _Exceptions:
    class ConditionalCheckFailedException(Exception):
        pass

    class TransactionCanceledException(Exception):
        pass


class FakeDynamo:
    exceptions = _Exceptions

    def __init__(self):
        self.items: dict[tuple[str, str], dict] = {}
        self.fail_next_transaction = 0
        self.transactions = 0

    @staticmethod
    def _key(item):
        return item["PK"]["S"], item["SK"]["S"]

    def put_item(self, TableName, Item, ConditionExpression=None):
        if ConditionExpression == "attribute_not_exists(PK)" and self._key(Item) in self.items:
            raise self.exceptions.ConditionalCheckFailedException()
        self.items[self._key(Item)] = copy.deepcopy(Item)

    def get_item(self, TableName, Key, ConsistentRead=False):
        item = self.items.get(self._key(Key))
        return {"Item": copy.deepcopy(item)} if item else {}

    def delete_item(self, TableName, Key, ConditionExpression=None):
        if self._key(Key) not in self.items:
            raise self.exceptions.ConditionalCheckFailedException()
        del self.items[self._key(Key)]

    def update_item(self, TableName, Key, UpdateExpression, ConditionExpression, ExpressionAttributeNames,
                    ExpressionAttributeValues, ReturnValues):
        assert ConditionExpression == "attribute_exists(PK)"
        item = self.items.get(self._key(Key))
        if not item:
            raise self.exceptions.ConditionalCheckFailedException()
        for part in UpdateExpression[len("SET "):].split(", "):
            name, value = part.split(" = ")
            item[ExpressionAttributeNames[name]] = ExpressionAttributeValues[value]
        return {"Attributes": copy.deepcopy(item)}

    def query(self, TableName, KeyConditionExpression, ExpressionAttributeValues, **kw):
        assert KeyConditionExpression == "PK = :pk AND begins_with(SK, :p)"
        pk, prefix = ExpressionAttributeValues[":pk"]["S"], ExpressionAttributeValues[":p"]["S"]
        rows = sorted(
            (copy.deepcopy(i) for (p, s), i in self.items.items() if p == pk and s.startswith(prefix)),
            key=lambda i: i["SK"]["S"],
            reverse=kw.get("ScanIndexForward") is False,
        )
        if kw.get("Select") == "COUNT":
            return {"Count": len(rows)}
        if "Limit" in kw:
            rows = rows[: kw["Limit"]]
        if kw.get("ProjectionExpression") == "PK, SK":
            rows = [{"PK": r["PK"], "SK": r["SK"]} for r in rows]
        return {"Items": rows}

    def batch_write_item(self, RequestItems):
        for batch in RequestItems.values():
            assert len(batch) <= 25
            for req in batch:
                self.items.pop(self._key(req["DeleteRequest"]["Key"]), None)

    def transact_write_items(self, TransactItems):
        self.transactions += 1
        if self.fail_next_transaction:
            self.fail_next_transaction -= 1
            raise self.exceptions.TransactionCanceledException()
        staged = copy.deepcopy(self.items)
        for op in TransactItems:
            if "Put" in op:
                put = op["Put"]
                key = self._key(put["Item"])
                if put.get("ConditionExpression") == "attribute_not_exists(PK)" and key in staged:
                    raise self.exceptions.TransactionCanceledException()
                staged[key] = copy.deepcopy(put["Item"])
            else:
                upd = op["Update"]
                item = staged.get(self._key(upd["Key"]))
                vals = upd["ExpressionAttributeValues"]
                if not item or item["current_stock"]["N"] != vals[":cur"]["N"]:
                    raise self.exceptions.TransactionCanceledException()
                item["current_stock"], item["updated_at"] = vals[":new"], vals[":u"]
        self.items = staged
