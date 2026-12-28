"""Append-only audit log + output sanitisation for the MCP server.

Every tool invocation (allowed or denied) is recorded with the AI identity,
tool name, sanitised arguments, decision, and outcome. Secrets, tokens,
private keys, card numbers, and password-like values are redacted before
anything touches disk. The log is a local SQLite DB with WAL off (simple
append semantics) and 0600 file mode, matching the panel's own stores.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

_REDACT_KEYS = {
    "password", "password_hash", "token", "api_key", "apikey", "secret",
    "private_key", "privatekey", "fernet_key", "totp_secret", "secret_enc",
    "card_number", "authorization", "bearer",
}
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_BEARER_RE = re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+")
_WG_KEY_RE = re.compile(r"[A-Za-z0-9+/]{43}=")

# Public identifiers are safe to expose (WireGuard public keys identify a
# peer; they cannot authenticate). Everything secret-shaped stays redacted.
_ALLOW_KEYS = {"public_key", "publickey"}


def sanitise(value: Any, *, depth: int = 0) -> Any:
    """Return a redacted copy safe for logs and AI responses."""
    if depth > 6:
        return "<truncated>"
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered in _ALLOW_KEYS:
                out[key] = item if isinstance(item, (str, int, float, bool, type(None))) else sanitise(item, depth=depth + 1)
            elif lowered in _REDACT_KEYS or lowered.endswith(("_key", "_secret", "_token", "_password")):
                out[key] = "<redacted>"
            else:
                out[key] = sanitise(item, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [sanitise(item, depth=depth + 1) for item in value[:200]]
    if isinstance(value, str):
        text = _BEARER_RE.sub("Bearer <redacted>", value)
        # Only redact card-like runs inside longer strings; keep short IDs.
        if len(text) > 24:
            text = _CARD_RE.sub("<redacted-card>", text)
        return text[:2000]
    return value


def sanitise_for_log(value: Any) -> str:
    try:
        return json.dumps(sanitise(value), ensure_ascii=False, default=str)[:8000]
    except (TypeError, ValueError):
        return "<unserialisable>"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS mcp_audit (
    id INTEGER PRIMARY KEY,
    ts INTEGER NOT NULL,
    identity TEXT NOT NULL,
    tool TEXT NOT NULL,
    operation_id TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL,
    args_json TEXT NOT NULL DEFAULT '{}',
    result_status TEXT NOT NULL DEFAULT '',
    error_code TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS mcp_audit_tool ON mcp_audit(tool, id);
"""


class AuditLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)
        if os.name != "posix":
            pass
        else:
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        return db

    def record(
        self,
        *,
        identity: str,
        tool: str,
        decision: str,
        args: Any = None,
        operation_id: str = "",
        result_status: str = "",
        error_code: str = "",
    ) -> int:
        with closing(self._connect()) as db:
            cur = db.execute(
                "INSERT INTO mcp_audit(ts, identity, tool, operation_id, decision, args_json, result_status, error_code) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    int(time.time()), identity, tool, operation_id, decision,
                    sanitise_for_log(args or {}), result_status, error_code,
                ),
            )
            return int(cur.lastrowid)

    def recent(self, limit: int = 100) -> list[dict]:
        limit = max(1, min(int(limit), 1000))
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM mcp_audit ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]
