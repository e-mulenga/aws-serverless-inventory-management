"""Sign-in context from the Application Load Balancer.

The load balancer authenticates users with Amazon Cognito before any request reaches this app and
adds a signed token in `x-amzn-oidc-data`. The app only forwards that token to the function, which
verifies it. The e-mail is decoded here for display only and is never trusted.
"""

from __future__ import annotations

import base64
import json

import streamlit as st

HEADER = "x-amzn-oidc-data"


def oidc_token() -> str:
    return str(st.context.headers.get(HEADER, "") or "")


def display_name(token: str) -> str:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return str(claims.get("email") or claims.get("username") or "")
    except (IndexError, ValueError):
        return ""


def require_sign_in() -> str:
    """Return the ALB token, or stop the page when the request did not come through the load balancer."""
    token = oidc_token()
    if not token:
        st.error("You are not signed in. Open the application through its public address.")
        st.stop()
    return token
