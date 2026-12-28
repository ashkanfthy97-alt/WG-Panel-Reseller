"""Independent AI-client identities for the MCP server.

Each AI client (ChatGPT, Manus, future agents) gets its own bearer token
from the environment (`WG_MCP_TOKEN_<IDENTITY>`). Tokens are compared in
constant time, are never logged, and can be revoked individually by
removing one env entry and restarting the MCP unit.

Transport note: tokens travel over HTTPS Streamable HTTP in production
(loopback bind + TLS-terminating reverse proxy, see MCP_DEPLOYMENT.md).
OAuth via the SDK's `token_verifier` is the documented upgrade path.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from .exceptions import AuthenticationError


@dataclass(frozen=True)
class Principal:
    identity: str  # e.g. "chatgpt", "manus"

    def audit_label(self) -> str:
        return self.identity


def _fingerprint(token: str) -> str:
    """Stable non-secret fingerprint for logs (never the token itself)."""
    return hashlib.sha256(token.encode()).hexdigest()[:12]


class TokenAuthenticator:
    def __init__(self, tokens: dict[str, str]):
        # Store hashes only; raw tokens never persist in memory beyond init.
        self._hashes: dict[str, str] = {
            identity: hashlib.sha256(token.encode()).hexdigest()
            for identity, token in tokens.items()
            if token
        }

    @property
    def identities(self) -> tuple[str, ...]:
        return tuple(sorted(self._hashes))

    def authenticate(self, authorization_header: str | None, api_key_header: str | None = None) -> Principal:
        supplied = _extract_token(authorization_header) or (api_key_header or "").strip()
        if not supplied:
            raise AuthenticationError("Missing bearer token.")
        supplied_hash = hashlib.sha256(supplied.encode()).hexdigest()
        for identity, expected_hash in self._hashes.items():
            if hmac.compare_digest(supplied_hash, expected_hash):
                return Principal(identity=identity)
        raise AuthenticationError("Invalid token.")

    def authenticate_token(self, supplied: str | None) -> Principal:
        return self.authenticate(None, supplied)


def _extract_token(authorization_header: str | None) -> str:
    header = (authorization_header or "").strip()
    if not header:
        return ""
    parts = header.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""
