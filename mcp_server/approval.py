"""Human-approval primitives for HIGH-risk MCP operations.

Flow (per docs/MCP_SECURITY_AUDIT.md):
  1. AI requests an operation -> server validates + hashes exact arguments
  2. Server issues a single-use operation ID (default TTL 10 minutes)
  3. A human reviews the exact operation outside the AI channel
  4. Human approves/rejects -> server records the decision
  5. Execution re-validates: ID exists, not expired, not consumed,
     argument hash still matches, identity matches
  6. Result is written to the audit log

An AI identity can never approve its own operation: `decide()` requires a
human actor label that differs from the requesting AI identity namespace
(`human:<name>`), enforced by prefix check.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .audit import sanitise_for_log
from .exceptions import ApprovalRequired, ValidationError

_SCHEMA = """
CREATE TABLE IF NOT EXISTS mcp_approvals (
    operation_id TEXT PRIMARY KEY,
    identity TEXT NOT NULL,
    tool TEXT NOT NULL,
    args_hash TEXT NOT NULL,
    args_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    decided_by TEXT NOT NULL DEFAULT '',
    decided_at INTEGER
);
"""


def args_hash(tool: str, args: dict) -> str:
    payload = json.dumps({"tool": tool, "args": args}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


class ApprovalStore:
    def __init__(self, path: str | Path, *, ttl_sec: int = 600):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.ttl_sec = ttl_sec
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        return db

    def request(self, *, identity: str, tool: str, args: dict) -> dict:
        operation_id = "op_" + secrets.token_urlsafe(24)
        now = int(time.time())
        with closing(self._connect()) as db:
            db.execute(
                "INSERT INTO mcp_approvals(operation_id, identity, tool, args_hash, args_json, created_at, expires_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    operation_id, identity, tool, args_hash(tool, args),
                    sanitise_for_log(args), now, now + self.ttl_sec,
                ),
            )
        return {
            "operation_id": operation_id,
            "status": "pending",
            "expires_in_sec": self.ttl_sec,
            "tool": tool,
            "message": "Human approval required. Share this operation_id with the owner; execution is blocked until approved.",
        }

    def decide(self, *, operation_id: str, human_actor: str, approve: bool) -> dict:
        if not human_actor.startswith("human:"):
            raise ApprovalRequired("Approvals must come from a human actor (prefix 'human:').")
        now = int(time.time())
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM mcp_approvals WHERE operation_id=?", (operation_id,)).fetchone()
            if row is None:
                raise ValidationError("Unknown operation_id.")
            if row["status"] != "pending":
                raise ApprovalRequired(f"Operation already {row['status']}; approvals are single-use.")
            if now > row["expires_at"]:
                db.execute("UPDATE mcp_approvals SET status='expired' WHERE operation_id=?", (operation_id,))
                raise ApprovalRequired("Operation expired; request it again.")
            new_status = "approved" if approve else "rejected"
            db.execute(
                "UPDATE mcp_approvals SET status=?, decided_by=?, decided_at=? WHERE operation_id=?",
                (new_status, human_actor, now, operation_id),
            )
        return {"operation_id": operation_id, "status": new_status, "decided_by": human_actor}

    def consume(self, *, operation_id: str, identity: str, tool: str, args: dict) -> None:
        """Validate + burn an approval right before execution."""
        now = int(time.time())
        expected = args_hash(tool, args)
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM mcp_approvals WHERE operation_id=?", (operation_id,)).fetchone()
            if row is None:
                raise ApprovalRequired("Unknown operation_id.")
            if row["identity"] != identity:
                raise ApprovalRequired("Approval belongs to a different AI identity.")
            if row["tool"] != tool:
                raise ApprovalRequired("Approval was issued for a different tool.")
            if row["args_hash"] != expected:
                raise ApprovalRequired("Arguments differ from the approved operation.")
            if row["status"] == "consumed":
                raise ApprovalRequired("Approval already consumed (replay blocked).")
            if row["status"] != "approved":
                raise ApprovalRequired(f"Operation is {row['status']}, not approved.")
            if now > row["expires_at"]:
                raise ApprovalRequired("Approval expired.")
            db.execute("UPDATE mcp_approvals SET status='consumed' WHERE operation_id=?", (operation_id,))
