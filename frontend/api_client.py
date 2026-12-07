"""Client for the inventory function.

The web service runs in private subnets without NAT, so it reaches the function through the Lambda
interface endpoint with a signed Invoke call (task role, lambda:InvokeFunction on one function). It
forwards the Application Load Balancer's signed `x-amzn-oidc-data` token; the function verifies it and
decides which shop's inventory the request may touch.
"""

from __future__ import annotations

import json
import os
from typing import Any

API_PREFIX = "/api/v1"
TIMEOUT_SECONDS = 15


class ApiError(Exception):
    """The inventory service returned an error or could not be reached."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def function_name() -> str:
    return os.environ.get("INVENTORY_FUNCTION_NAME", "").strip()


def _lambda_client() -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client(
        "lambda",
        region_name=os.environ.get("AWS_REGION", "af-south-1"),
        config=Config(read_timeout=TIMEOUT_SECONDS, connect_timeout=5, retries={"max_attempts": 2}),
    )


def request(
    method: str,
    path: str,
    token: str,
    body: dict[str, Any] | None = None,
    query: dict[str, str] | None = None,
    client: Any | None = None,
) -> Any:
    name = function_name()
    if not name:
        raise ApiError("INVENTORY_FUNCTION_NAME is not configured.")
    payload = {"method": method, "path": f"{API_PREFIX}{path}", "oidcData": token, "query": query or {}, "body": body}
    try:
        response = (client or _lambda_client()).invoke(
            FunctionName=name, InvocationType="RequestResponse", Payload=json.dumps(payload).encode("utf-8")
        )
    except Exception as exc:  # noqa: BLE001
        raise ApiError("Could not reach the inventory service. Please try again.") from exc

    if response.get("FunctionError"):
        raise ApiError("The inventory service failed. Please try again.")
    try:
        result = json.loads(response["Payload"].read())
        status = int(result.get("statusCode", 500))
        data = json.loads(result["body"]) if result.get("body") else None
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ApiError("The inventory service returned an unexpected response.") from exc

    if status >= 400:
        message = str(data.get("error") or "Request failed.") if isinstance(data, dict) else "Request failed."
        raise ApiError(message, status_code=status)
    return data


def list_products(token: str, search: str | None = None, client: Any | None = None) -> list[dict[str, Any]]:
    data = request("GET", "/products", token, query={"search": search} if search else None, client=client)
    return _expect_list(data)


def create_product(token: str, product: dict[str, Any], client: Any | None = None) -> dict[str, Any]:
    return request("POST", "/products", token, body=product, client=client)


def delete_product(token: str, product_id: str, client: Any | None = None) -> None:
    request("DELETE", f"/products/{product_id}", token, client=client)


def record_movement(token: str, product_id: str, kind: str, quantity: int, client: Any | None = None) -> dict[str, Any]:
    if kind not in {"restock", "sale"}:
        raise ApiError("Unknown stock action.")
    return request("POST", f"/products/{product_id}/{kind}", token, body={"quantity": quantity}, client=client)


def history(token: str, product_id: str, client: Any | None = None) -> list[dict[str, Any]]:
    return _expect_list(request("GET", f"/products/{product_id}/history", token, client=client))


def summary(token: str, client: Any | None = None) -> dict[str, Any]:
    data = request("GET", "/summary", token, client=client)
    if not isinstance(data, dict):
        raise ApiError("Summary response was malformed.")
    return data


def _expect_list(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ApiError("Unexpected response shape.")
    return data
