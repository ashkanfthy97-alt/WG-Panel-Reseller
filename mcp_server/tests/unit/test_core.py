"""Unit tests: auth, permissions, audit sanitisation, approvals, rate limit."""
from __future__ import annotations

import pytest

from mcp_server.approval import ApprovalStore
from mcp_server.audit import AuditLog, sanitise
from mcp_server.auth import TokenAuthenticator
from mcp_server.exceptions import ApprovalRequired, AuthenticationError, PermissionDenied, RateLimited
from mcp_server.middleware.authorization import RateLimiter
from mcp_server.permissions import authorize, permissions_for, register_tool, TOOL_POLICIES


TOKENS = {"chatgpt": "c" * 40, "manus": "m" * 40}


def test_auth_accepts_each_identity_independently():
    auth = TokenAuthenticator(TOKENS)
    assert auth.authenticate("Bearer " + "c" * 40).identity == "chatgpt"
    assert auth.authenticate("Bearer " + "m" * 40).identity == "manus"


def test_auth_rejects_wrong_and_missing_tokens():
    auth = TokenAuthenticator(TOKENS)
    with pytest.raises(AuthenticationError):
        auth.authenticate("Bearer wrong-token")
    with pytest.raises(AuthenticationError):
        auth.authenticate(None)


def test_default_permissions_allow_operations_except_payment_approval():
    perms = permissions_for("manus", {})
    assert "customers.read" in perms
    assert "resellers.write" in perms
    assert "wireguard.enable" in perms
    assert "payments.approve" not in perms
    assert "wireguard.delete" not in perms


def test_payment_approval_is_never_granted_even_if_configured():
    # Owner rule v2.1.21: payments.approve is stripped from every AI scope,
    # even when explicitly configured in env.
    register_tool("unit_probe_tool", "payments.approve")
    with pytest.raises(PermissionDenied):
        authorize("manus", "unit_probe_tool", {})
    with pytest.raises(PermissionDenied):
        authorize("manus", "unit_probe_tool", {"manus": frozenset({"payments.approve"})})
    assert "payments.approve" not in permissions_for(
        "manus", {"manus": frozenset({"payments.approve", "resellers.write"})}
    )


def test_sanitise_redacts_secrets_and_cards():
    raw = {
        "password": "hunter2",
        "private_key": "abc=",
        "nested": {"api_key": "k", "name": "shop"},
        "note": "card 1234 5678 9012 3456 paid",
        "items": [{"token": "t"}],
    }
    out = sanitise(raw)
    assert out["password"] == "<redacted>"
    assert out["private_key"] == "<redacted>"
    assert out["nested"]["api_key"] == "<redacted>"
    assert out["nested"]["name"] == "shop"
    assert "<redacted-card>" in out["note"]
    assert out["items"][0]["token"] == "<redacted>"


def test_audit_log_records_and_never_stores_secrets(tmp_path):
    log = AuditLog(tmp_path / "audit.sqlite3")
    log.record(identity="manus", tool="get_customers", decision="allowed", args={"password": "x", "q": "ali"})
    rows = log.recent(limit=10)
    assert rows and rows[0]["identity"] == "manus"
    assert "hunter" not in rows[0]["args_json"]
    assert "<redacted>" in rows[0]["args_json"]


def test_approval_single_use_and_arg_bound(tmp_path):
    store = ApprovalStore(tmp_path / "approvals.sqlite3", ttl_sec=600)
    req = store.request(identity="manus", tool="execute_peer_toggle", args={"peer_id": 7, "enabled": False})
    op = req["operation_id"]
    # AI cannot approve itself
    with pytest.raises(ApprovalRequired):
        store.decide(operation_id=op, human_actor="manus", approve=True)
    decided = store.decide(operation_id=op, human_actor="human:owner", approve=True)
    assert decided["status"] == "approved"
    # Wrong args blocked
    with pytest.raises(ApprovalRequired):
        store.consume(operation_id=op, identity="manus", tool="execute_peer_toggle", args={"peer_id": 8, "enabled": False})
    # Correct consume works exactly once
    store.consume(operation_id=op, identity="manus", tool="execute_peer_toggle", args={"peer_id": 7, "enabled": False})
    with pytest.raises(ApprovalRequired):
        store.consume(operation_id=op, identity="manus", tool="execute_peer_toggle", args={"peer_id": 7, "enabled": False})


def test_rate_limiter_blocks_burst():
    limiter = RateLimiter(per_minute=3)
    for _ in range(3):
        limiter.check("manus")
    with pytest.raises(RateLimited):
        limiter.check("manus")
    limiter.check("chatgpt")  # other identity unaffected


def test_every_registered_tool_has_policy():
    # Importing business tools registers the full catalog.
    import mcp_server.tools.business  # noqa: F401

    assert len(TOOL_POLICIES) >= 40
    for name, policy in TOOL_POLICIES.items():
        assert policy.name == name
        assert policy.permission
