"""Security tests: unauthenticated, cross-identity, leakage, injection-ish input."""
from __future__ import annotations

import pytest

from mcp_server.audit import AuditLog, sanitise
from mcp_server.auth import TokenAuthenticator
from mcp_server.exceptions import AuthenticationError, McpError, PermissionDenied
from mcp_server.middleware.authorization import RateLimiter
from mcp_server.tools import ToolRuntime

# Register the production tool policies (fail-closed registry).
import mcp_server.tools.business  # noqa: E402,F401

TOKENS = {"chatgpt": "c" * 40, "manus": "m" * 40}


def _runtime(tmp_path, perms=None):
    return ToolRuntime(
        audit=AuditLog(tmp_path / "audit.sqlite3"),
        configured_permissions=perms or {},
        rate_limiter=RateLimiter(per_minute=100),
    )


def test_unauthenticated_identity_cannot_invoke(tmp_path):
    runtime = _runtime(tmp_path)
    with pytest.raises(McpError) as exc:
        runtime.invoke("", "get_customers", {}, lambda: {"ok": True})
    assert exc.value.code == "unauthorized"
    rows = runtime.audit.recent(limit=5)
    assert rows[0]["decision"] == "denied"


def test_cross_identity_scope_isolation(tmp_path):
    # Manus scoped to analytics only must not read payments.
    runtime = _runtime(tmp_path, perms={"manus": frozenset({"analytics.read"})})
    with pytest.raises(PermissionDenied):
        runtime.invoke("manus", "get_pending_payments", {}, lambda: {"ok": True})
    out = runtime.invoke("manus", "get_business_health", {}, lambda: {"ok": True})
    assert out["ok"] is True


def test_unknown_tool_fails_closed(tmp_path):
    runtime = _runtime(tmp_path)
    with pytest.raises(Exception):
        runtime.invoke("manus", "delete_everything", {}, lambda: {"ok": True})


def test_output_sanitisation_blocks_secret_fields():
    payload = {
        "peer": {"id": 1, "public_key": "PUB", "private_key": "PRIVSECRET"},
        "node": {"api_key": "NODESECRET"},
        "customer": {"username": "shop", "password_hash": "HASH"},
    }
    out = sanitise(payload)
    blob = str(out)
    assert "PRIVSECRET" not in blob
    assert "NODESECRET" not in blob
    assert "HASH" not in blob
    assert out["peer"]["public_key"] == "PUB"


def test_token_comparison_rejects_near_miss():
    auth = TokenAuthenticator(TOKENS)
    with pytest.raises(AuthenticationError):
        auth.authenticate("Bearer " + "c" * 39 + "x")
    with pytest.raises(AuthenticationError):
        auth.authenticate("Bearer " + "m" * 40 + "extra")


def test_malformed_input_is_treated_as_data(tmp_path):
    runtime = _runtime(tmp_path)
    out = runtime.invoke(
        "manus", "search_customers",
        {"query": "'; DROP TABLE customers; --"},
        lambda: {"customers": []},
    )
    assert out == {"customers": []}
