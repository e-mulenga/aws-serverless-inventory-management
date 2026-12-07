"""Shared helpers: structured logging, environment access and HTTP-style responses."""

from __future__ import annotations

import base64
import json
import logging
import os
from decimal import Decimal
from typing import Any


def configure_logging() -> logging.Logger:
    log = logging.getLogger("inventory")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
    log.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
    log.propagate = False
    return log


logger = configure_logging()


def log_event(level: int, message: str, **fields: Any) -> None:
    """Emit one structured JSON log line. Fields are ids, counts and codes, never product or user text."""
    logger.log(level, json.dumps({"message": message, **fields}, default=str))


def get_env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def get_env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return default if raw in (None, "") else int(raw)


class _Encoder(json.JSONEncoder):
    def default(self, o: Any) -> Any:  # noqa: D102
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        return super().default(o)


def api_response(status_code: int, body: dict[str, Any] | list[Any] | None) -> dict[str, Any]:
    """Shape shared by the HTTP API (payload 2.0) and the direct invocation path."""
    response: dict[str, Any] = {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    }
    response["body"] = "" if body is None else json.dumps(body, cls=_Encoder)
    return response


def error_response(status_code: int, message: str) -> dict[str, Any]:
    return api_response(status_code, {"error": message})


def parse_json_body(event: dict[str, Any], max_bytes: int = 20_000) -> dict[str, Any]:
    body = event.get("body")
    if body is None or body == "":
        return {}
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    if isinstance(body, dict):
        return body
    if len(str(body).encode("utf-8")) > max_bytes:
        raise ValueError("Request body is too large.")
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValueError("Request body must be valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Request body must be a JSON object.")
    return parsed
