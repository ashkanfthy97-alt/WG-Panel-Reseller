"""Reseller administration via the panel's MCP bridge.

All mutations go through POST /api/portal/mcp-reseller-admin on the panel,
which reuses the exact owner service bodies used by the admin UI / Telegram
admin bot (interface provisioning, approval, renewal, quota). This service
never writes the reseller SQLite database directly.

Payment approval is not part of this bridge at all.
"""
from __future__ import annotations

import re
import secrets
import time

import httpx

from ..audit import sanitise
from ..exceptions import NotFound, UpstreamUnavailable, ValidationError

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,80}$")


def _request_id(value: str | None = None) -> str:
    if value and _REQUEST_ID_RE.match(value):
        return value
    return "mcp-" + secrets.token_urlsafe(24)[:60]


class ResellerAdminService:
    def __init__(self, base_url: str, api_key: str = "", timeout_sec: float = 30.0, transport=None):
        self.base_url = (base_url or "http://127.0.0.1:8000").rstrip("/")
        self.api_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec
        self._transport = transport  # tests only (httpx.MockTransport)

    def _call(self, identity: str, action: str, payload: dict | None = None,
              request_id: str | None = None) -> dict:
        if not identity:
            raise ValidationError("Authenticated AI identity is required.")
        headers = {
            "Accept": "application/json",
            "X-WG-MCP-Identity": identity,
        }
        if self.api_key:
            headers["X-API-KEY"] = self.api_key
        body = {
            "action": action,
            "payload": payload or {},
            "request_id": _request_id(request_id),
        }
        try:
            with httpx.Client(timeout=self.timeout_sec, transport=self._transport) as client:
                resp = client.post(
                    f"{self.base_url}/api/portal/mcp-reseller-admin",
                    headers=headers, json=body,
                )
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable("Panel reseller bridge is unreachable.") from exc
        if resp.status_code == 404:
            raise NotFound("Reseller not found.")
        if resp.status_code in (401, 403):
            raise UpstreamUnavailable("Panel rejected the MCP reseller bridge credentials.")
        if resp.status_code == 409:
            # e.g. interface_review_required — surface the panel message.
            try:
                data = resp.json()
            except ValueError:
                data = {}
            raise ValidationError(str(data.get("message") or "Panel requires manual interface review."))
        if resp.status_code >= 400:
            try:
                data = resp.json()
                message = data.get("message") or data.get("error") or f"Panel HTTP {resp.status_code}"
            except ValueError:
                message = f"Panel HTTP {resp.status_code}"
            raise ValidationError(str(message))
        try:
            data = resp.json()
        except ValueError as exc:
            raise UpstreamUnavailable("Panel returned a non-JSON response.") from exc
        return data if isinstance(data, dict) else {"data": data}

    # -- operations ----------------------------------------------------------
    def create_reseller(self, identity: str, username: str, password: str,
                        max_peers: int = 100) -> dict:
        """Create a pending reseller with automatic interface provisioning."""
        if not isinstance(username, str) or not username.strip():
            raise ValidationError("username is required.")
        if not isinstance(password, str) or len(password) < 12:
            raise ValidationError("Password must be at least 12 characters (panel rule).")
        if type(max_peers) is not int or not 1 <= max_peers <= 10000:
            raise ValidationError("max_peers must be between 1 and 10000.")
        result = self._call(identity, "create", {
            "username": username.strip(),
            "password": password,
            "max_peers": max_peers,
        })
        return sanitise(result)

    def approve_reseller(self, identity: str, reseller_id: int, days: int = 15) -> dict:
        if type(reseller_id) is not int or reseller_id < 1:
            raise ValidationError("reseller_id must be a positive integer.")
        if type(days) is not int or not 1 <= days <= 366:
            raise ValidationError("days must be between 1 and 366.")
        return sanitise(self._call(identity, "approve", {"id": reseller_id, "days": days}))

    def create_trial_reseller(self, identity: str, username: str, password: str,
                              days: int = 15, max_peers: int = 100) -> dict:
        """One-step trial: create + approve for `days` (default 15)."""
        created = self.create_reseller(identity, username, password, max_peers=max_peers)
        account = created.get("account") or {}
        account_id = account.get("id")
        if not account_id:
            return {"created": created, "approved": None,
                    "note": "Created but no account id returned; approve manually."}
        approved = self.approve_reseller(identity, int(account_id), days=days)
        approved_account = approved.get("account") or {}
        return {
            "created": created,
            "approved": approved,
            "reseller_id": int(account_id),
            "username": approved_account.get("username") or username,
            "active": bool(approved_account.get("active")),
            "enabled": approved_account.get("enabled"),
            "expires_at": approved_account.get("expires_at"),
            "trial_days": days,
            "login_url_hint": "Reseller can sign in at the panel reseller login with the username/password given to the AI.",
        }

    def set_reseller_enabled(self, identity: str, reseller_id: int, enabled: bool) -> dict:
        if type(reseller_id) is not int or reseller_id < 1:
            raise ValidationError("reseller_id must be a positive integer.")
        action = "enable" if enabled else "disable"
        return sanitise(self._call(identity, action, {"id": reseller_id}))

    def renew_reseller(self, identity: str, reseller_id: int, days: int,
                       request_id: str | None = None) -> dict:
        if type(reseller_id) is not int or reseller_id < 1:
            raise ValidationError("reseller_id must be a positive integer.")
        if type(days) is not int or not 1 <= days <= 366:
            raise ValidationError("days must be between 1 and 366.")
        return sanitise(self._call(
            identity, "renew", {"id": reseller_id, "days": days},
            request_id=request_id or f"mcp-renew-{reseller_id}-{int(time.time())}",
        ))

    def set_reseller_quota(self, identity: str, reseller_id: int, max_peers: int) -> dict:
        if type(reseller_id) is not int or reseller_id < 1:
            raise ValidationError("reseller_id must be a positive integer.")
        if type(max_peers) is not int or not 1 <= max_peers <= 10000:
            raise ValidationError("max_peers must be between 1 and 10000.")
        return sanitise(self._call(identity, "quota", {"id": reseller_id, "max_peers": max_peers}))

    def revoke_reseller_approval(self, identity: str, reseller_id: int) -> dict:
        if type(reseller_id) is not int or reseller_id < 1:
            raise ValidationError("reseller_id must be a positive integer.")
        return sanitise(self._call(identity, "revoke", {"id": reseller_id}))
