"""Low-stock alerts from the DynamoDB stream.

The stream delivers every change to the table. An alert is sent once, when a sale takes a product from
above its threshold to at or below it. Edits to a threshold, price or name never alert, and neither
does a second sale of a product that is already low. Failures are reported per record so only the
failed records are retried, and records that keep failing go to the dead-letter queue.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from utils import get_env, log_event

_sns: Any = None


def _client() -> Any:
    global _sns  # noqa: PLW0603 - one client per warm container
    if _sns is None:
        import boto3

        _sns = boto3.client("sns")
    return _sns


def _num(image: dict[str, Any], field: str) -> int | None:
    try:
        return int(image[field]["N"])
    except (KeyError, ValueError, TypeError):
        return None


def crossed_low_stock(record: dict[str, Any]) -> dict[str, Any] | None:
    """Return the product facts when this change newly puts a product at or below its threshold."""
    if record.get("eventName") != "MODIFY":
        return None
    change = record.get("dynamodb", {})
    new, old = change.get("NewImage") or {}, change.get("OldImage") or {}
    if new.get("entity", {}).get("S") != "PRODUCT":
        return None
    new_stock, old_stock = _num(new, "current_stock"), _num(old, "current_stock")
    new_threshold, old_threshold = _num(new, "low_stock_threshold"), _num(old, "low_stock_threshold")
    if None in (new_stock, old_stock, new_threshold, old_threshold):
        return None
    if new_stock < old_stock and new_stock <= new_threshold and old_stock > old_threshold:
        return {
            "name": new.get("name", {}).get("S", "Unknown product"),
            "category": new.get("category", {}).get("S", ""),
            "stock": new_stock,
            "threshold": new_threshold,
            "price": new.get("price", {}).get("N", ""),
        }
    return None


def message_for(facts: dict[str, Any], currency: str) -> tuple[str, str]:
    out = facts["stock"] == 0
    subject = f"{'Out of stock' if out else 'Low stock'}: {facts['name']}"[:100]
    body = (
        f"{'Out of stock' if out else 'Low stock'} alert\n\n"
        f"Product:   {facts['name']}\n"
        f"Category:  {facts['category']}\n"
        f"Stock:     {facts['stock']} units\n"
        f"Threshold: {facts['threshold']} units\n"
        f"Price:     {currency} {facts['price']}\n"
    )
    return subject, body


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    topic = get_env("ALERT_TOPIC_ARN")
    currency = os.environ.get("CURRENCY_CODE", "KES")
    failures: list[dict[str, str]] = []
    sent = 0
    for record in event.get("Records", []):
        facts = crossed_low_stock(record)
        if facts is None:
            continue
        subject, body = message_for(facts, currency)
        try:
            _client().publish(TopicArn=topic, Subject=subject, Message=body)
            sent += 1
        except Exception:  # noqa: BLE001 - retried by the event source mapping
            sequence = record.get("dynamodb", {}).get("SequenceNumber", "")
            failures.append({"itemIdentifier": sequence})
            log_event(logging.ERROR, "alert_publish_failed", sequence=sequence)
    log_event(logging.INFO, "alerts_processed", records=len(event.get("Records", [])), sent=sent, failed=len(failures))
    return {"batchItemFailures": failures}
