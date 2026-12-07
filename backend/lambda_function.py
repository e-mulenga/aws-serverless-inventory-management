"""Inventory API function.

Two ways in, one per deployed function (AUTH_MODE), so neither can be used to reach the other:
  * AUTH_MODE=jwt, HTTP API (payload 2.0): the Cognito JWT authorizer already verified the token; the
    owner is `sub`. Only API Gateway may invoke this function.
  * AUTH_MODE=alb, direct invocation from the web service: {"method", "path", "query", "body",
    "oidcData"}. The function verifies the load balancer's signed token before it trusts the owner.
    A caller cannot supply API Gateway style claims here: that event shape is refused in this mode.

Every item is stored under the owner's partition, so a caller can only reach their own inventory.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from identity import IdentityError, user_from_http_event, verify_alb_identity
from models import (
    ConflictError,
    NotFoundError,
    ValidationError,
    clean_product_id,
    is_low_stock,
    parse_new_product,
    parse_product_update,
    parse_quantity,
)
from repository import InventoryRepository
from utils import api_response, error_response, log_event, parse_json_body

_PREFIX = "/api/v1"
_ID = r"([0-9a-f-]{36})"
_ROUTES: list[tuple[str, re.Pattern[str], str]] = [
    ("GET", re.compile(r"^/products$"), "list_products"),
    ("POST", re.compile(r"^/products$"), "create_product"),
    ("GET", re.compile(r"^/products/low-stock$"), "low_stock"),
    ("GET", re.compile(r"^/summary$"), "summary"),
    ("GET", re.compile(rf"^/products/{_ID}$"), "get_product"),
    ("PUT", re.compile(rf"^/products/{_ID}$"), "update_product"),
    ("DELETE", re.compile(rf"^/products/{_ID}$"), "delete_product"),
    ("POST", re.compile(rf"^/products/{_ID}/restock$"), "restock"),
    ("POST", re.compile(rf"^/products/{_ID}/sale$"), "sale"),
    ("GET", re.compile(rf"^/products/{_ID}/history$"), "history"),
]

_repo: InventoryRepository | None = None


def repository() -> InventoryRepository:
    global _repo  # noqa: PLW0603 - one client per warm container
    if _repo is None:
        _repo = InventoryRepository()
    return _repo


def _route(method: str, path: str) -> tuple[str, list[str]] | None:
    if path.startswith(_PREFIX):
        path = path[len(_PREFIX) :]
    path = path.rstrip("/") or "/"
    for route_method, pattern, name in _ROUTES:
        match = pattern.match(path)
        if match and route_method == method:
            return name, list(match.groups())
    return None


def _owner_and_request(event: dict[str, Any]) -> tuple[str, str, str, dict[str, Any], dict[str, Any]]:
    """Return (owner, method, path, query, body-event)."""
    mode = os.environ.get("AUTH_MODE", "")
    if mode == "jwt" and "requestContext" in event and "routeKey" in event:
        http = event["requestContext"].get("http", {})
        return (
            user_from_http_event(event),
            str(http.get("method", "")).upper(),
            str(event.get("rawPath", "")),
            event.get("queryStringParameters") or {},
            event,
        )
    if mode == "alb" and "oidcData" in event and "method" in event:
        owner = verify_alb_identity(
            str(event.get("oidcData", "")),
            expected_signer=os.environ.get("ALB_ARN", ""),
            region=os.environ.get("ALB_REGION", ""),
            key_url_template=os.environ.get(
                "ALB_KEY_URL_TEMPLATE", "https://public-keys.auth.elb.{region}.amazonaws.com/{kid}"
            ),
        )
        return (
            owner,
            str(event.get("method", "")).upper(),
            str(event.get("path", "")),
            event.get("query") or {},
            {"body": event.get("body")},
        )
    raise ValidationError("Unsupported request.")


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    request_id = getattr(context, "aws_request_id", "local")
    try:
        owner, method, path, query, body_event = _owner_and_request(event)
    except IdentityError:
        log_event(logging.WARNING, "identity_rejected", request_id=request_id)
        return error_response(401, "Unauthorized.")
    except ValidationError as exc:
        return error_response(400, str(exc))

    matched = _route(method, path)
    if matched is None:
        return error_response(404, "Route not found.")
    name, args = matched
    log_event(logging.INFO, "request_received", route=name, request_id=request_id)

    try:
        return _dispatch(name, args, owner, query, body_event)
    except ValidationError as exc:
        return error_response(422, str(exc))
    except NotFoundError as exc:
        return error_response(404, str(exc))
    except ConflictError as exc:
        return error_response(409, str(exc))
    except ValueError as exc:
        return error_response(400, str(exc))
    except Exception:  # noqa: BLE001 - last resort: log the type, never the content
        log_event(logging.ERROR, "unhandled_error", route=name, request_id=request_id)
        return error_response(500, "Internal server error.")


def _dispatch(name: str, args: list[str], owner: str, query: dict[str, Any], body_event: dict[str, Any]) -> dict[str, Any]:
    repo = repository()
    if name == "list_products":
        search = query.get("search")
        if search is not None and (not isinstance(search, str) or len(search) > 100):
            raise ValidationError("Search text is not valid.")
        return api_response(200, repo.list_products(owner, search=search or None))
    if name == "create_product":
        return api_response(201, repo.create_product(owner, parse_new_product(parse_json_body(body_event))))
    if name == "low_stock":
        return api_response(200, [p for p in repo.list_products(owner) if is_low_stock(p)])
    if name == "summary":
        products = repo.list_products(owner)
        return api_response(
            200,
            {
                "products": len(products),
                "low_stock": sum(1 for p in products if is_low_stock(p)),
                "out_of_stock": sum(1 for p in products if p["current_stock"] == 0),
                "stock_value": round(sum(p["price"] * p["current_stock"] for p in products), 2),
            },
        )
    product_id = clean_product_id(args[0])
    if name == "get_product":
        return api_response(200, repo.get_product(owner, product_id))
    if name == "update_product":
        return api_response(200, repo.update_product(owner, product_id, parse_product_update(parse_json_body(body_event))))
    if name == "delete_product":
        repo.delete_product(owner, product_id)
        return api_response(204, None)
    if name in {"restock", "sale"}:
        quantity = parse_quantity(parse_json_body(body_event))
        return api_response(200, repo.record_movement(owner, product_id, name, quantity))
    if name == "history":
        return api_response(200, repo.history(owner, product_id))
    raise ValidationError("Unsupported request.")
