"""Caller identity.

Two paths reach the function:
  * HTTP API: the API's JWT authorizer (Amazon Cognito) has already verified the token; the user is
    the `sub` claim in the request context.
  * Direct invocation from the web service: the Application Load Balancer authenticated the user with
    Cognito and signed `x-amzn-oidc-data` (ES256). The web service forwards that token and this module
    verifies the signature, the signer (our load balancer) and the expiry before trusting the user.
"""

from __future__ import annotations

import re
import urllib.request
from typing import Any, Callable

import jwt

USER_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:@-]{3,128}$")
_KID_PATTERN = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_KEY_CACHE: dict[str, str] = {}


class IdentityError(Exception):
    """The caller could not be identified."""


def _default_fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"Accept": "text/plain"})  # noqa: S310 - fixed https host
    with urllib.request.urlopen(request, timeout=3) as response:  # noqa: S310  # nosec B310
        return response.read().decode("utf-8")


def clean_user_id(value: Any) -> str:
    user = str(value or "")
    if not USER_ID_PATTERN.match(user):
        raise IdentityError("The caller identity is missing or malformed.")
    return user


def user_from_http_event(event: dict[str, Any]) -> str:
    claims = (
        event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    )
    return clean_user_id(claims.get("sub"))


def _public_key(kid: str, region: str, template: str, fetch: Callable[[str], str]) -> str:
    # `kid` comes from an unverified header, so it is restricted before it becomes part of a URL.
    if not _KID_PATTERN.match(kid):
        raise IdentityError("Unexpected key id.")
    if kid not in _KEY_CACHE:
        try:
            _KEY_CACHE[kid] = fetch(template.format(region=region, kid=kid))
        except Exception as exc:  # noqa: BLE001 - any fetch failure means no trusted key
            raise IdentityError("Could not retrieve the load balancer public key.") from exc
    return _KEY_CACHE[kid]


def verify_alb_identity(
    token: str,
    *,
    expected_signer: str,
    region: str,
    key_url_template: str,
    fetch: Callable[[str], str] | None = None,
) -> str:
    """Return the verified user id from an ALB `x-amzn-oidc-data` token, or raise IdentityError."""
    if not token or not expected_signer:
        raise IdentityError("Missing token or load balancer identity.")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise IdentityError("Malformed token.") from exc
    if header.get("alg") != "ES256":
        raise IdentityError("Unexpected token algorithm.")
    if header.get("signer") != expected_signer:
        raise IdentityError("Token was not signed by this load balancer.")
    key = _public_key(str(header.get("kid", "")), region, key_url_template, fetch or _default_fetch)
    try:
        claims = jwt.decode(token, key, algorithms=["ES256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError as exc:
        raise IdentityError("Token verification failed.") from exc
    return clean_user_id(claims.get("sub"))
