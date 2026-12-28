"""Authentication helpers for MCP transports.

Streamable HTTP clients (ChatGPT / Manus) present
`Authorization: Bearer <token>`. The SDK v2 can enforce auth via a
`token_verifier`, but tool-level enforcement in this server is explicit:
every tool resolves the principal from request headers, authorizes against
the permission registry, rate-limits, audits, and only then executes.
This keeps one auditable path for stdio (local dev/tests) and HTTP.
"""
from __future__ import annotations

import os

from ..auth import Principal, TokenAuthenticator
from ..exceptions import AuthenticationError

# Optional test/dev override: when WG_MCP_DEV_IDENTITY is set (local only),
# tools may run without a header. Never set this in production.
_DEV_IDENTITY = (os.environ.get("WG_MCP_DEV_IDENTITY") or "").strip().lower()


def principal_from_headers(authenticator: TokenAuthenticator, headers: dict | None) -> Principal:
    headers = headers or {}
    lowered = {str(k).lower(): v for k, v in headers.items()}
    authorization = lowered.get("authorization")
    api_key = lowered.get("x-api-key")
    try:
        return authenticator.authenticate(authorization, api_key)
    except AuthenticationError:
        if _DEV_IDENTITY and _DEV_IDENTITY in authenticator.identities:
            return Principal(identity=_DEV_IDENTITY)
        raise
