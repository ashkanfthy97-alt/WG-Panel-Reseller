"""Reseller admin service tests (mocked panel bridge, no network)."""
from __future__ import annotations

import json

import httpx
import pytest

from mcp_server.exceptions import ValidationError
from mcp_server.services.reseller_admin_service import ResellerAdminService


def _handler(calls):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        calls.append((request, body))
        action = body["action"]
        if action == "create":
            return httpx.Response(200, json={"account": {"id": 42, "username": body["payload"]["username"],
                                                          "active": False, "enabled": True,
                                                          "password_hash": "SHOULD-NOT-LEAK"}})
        if action == "approve":
            return httpx.Response(200, json={"account": {"id": body["payload"]["id"], "username": "shop1",
                                                          "active": True, "enabled": True,
                                                          "expires_at": "2027-01-12"}})
        return httpx.Response(200, json={"account": {"id": body["payload"].get("id", 42), "enabled": action == "enable"}})
    return handler


def _service(calls):
    return ResellerAdminService("http://panel.test", "server-key", transport=httpx.MockTransport(_handler(calls)))


def test_create_trial_creates_and_approves_15_days():
    calls = []
    svc = _service(calls)
    out = svc.create_trial_reseller("manus", "shop1", "a-very-long-password", days=15, max_peers=50)
    assert [c[1]["action"] for c in calls] == ["create", "approve"]
    assert calls[0][1]["payload"]["username"] == "shop1"
    assert calls[1][1]["payload"] == {"id": 42, "days": 15}
    # identity + server key forwarded to the panel bridge
    assert calls[0][0].headers["x-wg-mcp-identity"] == "manus"
    assert calls[0][0].headers["x-api-key"] == "server-key"
    assert out["active"] is True and out["reseller_id"] == 42 and out["trial_days"] == 15
    # password hash never leaves the service
    assert "SHOULD-NOT-LEAK" not in json.dumps(out)


def test_create_rejects_short_password():
    svc = _service([])
    with pytest.raises(ValidationError):
        svc.create_reseller("manus", "shop1", "short")


def test_disable_enable_renew_quota_actions():
    calls = []
    svc = _service(calls)
    svc.set_reseller_enabled("chatgpt", 7, False)
    svc.set_reseller_enabled("chatgpt", 7, True)
    svc.renew_reseller("chatgpt", 7, 30)
    svc.set_reseller_quota("chatgpt", 7, 200)
    svc.revoke_reseller_approval("chatgpt", 7)
    assert [c[1]["action"] for c in calls] == ["disable", "enable", "renew", "quota", "revoke"]
    assert calls[2][1]["payload"] == {"id": 7, "days": 30}
    # renew carries an idempotency request id
    assert len(calls[2][1]["request_id"]) >= 16
