"""Product and stock-movement rules. Plain Python, so the function package has no extra dependencies.

Business rules live here and in the repository: names are clean text, money has two decimals, stock
never goes negative. DynamoDB stores each owner's items under their own partition key.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

MAX_TEXT = 100
MAX_PRICE = Decimal("10000000")
MAX_STOCK = 1_000_000
PRODUCT_ID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

# Letters in any script, digits, space and a short list of punctuation. Anything else is rejected,
# which keeps markup and control characters out of names, alerts and logs.
_TEXT_PATTERN = re.compile(r"^[\w \-'.,()/&+#@!%]+$", re.UNICODE)


class ValidationError(ValueError):
    """Input that breaks a rule; the message is safe to show to the caller."""


class NotFoundError(LookupError):
    """The product does not exist for this owner."""


class ConflictError(RuntimeError):
    """Concurrent updates kept colliding; the caller can retry."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def clean_text(value: Any, field: str, default: str | None = None) -> str:
    if value is None and default is not None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    text = " ".join(value.split())
    if not text:
        raise ValidationError(f"{field} cannot be empty.")
    if len(text) > MAX_TEXT:
        raise ValidationError(f"{field} must be at most {MAX_TEXT} characters.")
    if not _TEXT_PATTERN.match(text):
        raise ValidationError(f"{field} contains characters that are not allowed.")
    return text


def clean_price(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValidationError("Price must be a number.")
    try:
        price = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("Price must be a number.") from exc
    if not price.is_finite() or price < 0 or price > MAX_PRICE:
        raise ValidationError("Price must be between 0 and 10,000,000.")
    return price


def clean_count(value: Any, field: str, minimum: int = 0, maximum: int = MAX_STOCK) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be a whole number.")
    if value < minimum or value > maximum:
        raise ValidationError(f"{field} must be between {minimum} and {maximum}.")
    return value


def clean_product_id(value: Any) -> str:
    if not isinstance(value, str) or not PRODUCT_ID_PATTERN.match(value):
        raise ValidationError("Product id is not valid.")
    return value


@dataclass(frozen=True)
class NewProduct:
    name: str
    category: str
    price: Decimal
    starting_stock: int
    low_stock_threshold: int


def parse_new_product(body: dict[str, Any]) -> NewProduct:
    return NewProduct(
        name=clean_text(body.get("name"), "Name"),
        category=clean_text(body.get("category"), "Category", default="Uncategorized"),
        price=clean_price(body.get("price")),
        starting_stock=clean_count(body.get("starting_stock", 0), "Starting stock"),
        low_stock_threshold=clean_count(body.get("low_stock_threshold", 10), "Low stock threshold"),
    )


def parse_product_update(body: dict[str, Any]) -> dict[str, Any]:
    """Only the fields that were sent. Stock is changed by movements, never by an update."""
    changes: dict[str, Any] = {}
    if "name" in body:
        changes["name"] = clean_text(body["name"], "Name")
    if "category" in body:
        changes["category"] = clean_text(body["category"], "Category")
    if "price" in body:
        changes["price"] = clean_price(body["price"])
    if "low_stock_threshold" in body:
        changes["low_stock_threshold"] = clean_count(body["low_stock_threshold"], "Low stock threshold")
    if not changes:
        raise ValidationError("Nothing to update.")
    return changes


def parse_quantity(body: dict[str, Any]) -> int:
    if "quantity" not in body:
        raise ValidationError("Quantity is required.")
    return clean_count(body["quantity"], "Quantity", minimum=1)


def is_low_stock(product: dict[str, Any]) -> bool:
    return int(product["current_stock"]) <= int(product["low_stock_threshold"])
