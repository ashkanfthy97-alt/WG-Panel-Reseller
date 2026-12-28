"""Read-only access to the native reseller store.

Backed by `deploy/linux/reseller_store.ResellerStore` schema (separate
SQLite, `user_version=7`). Opened read-only; password hashes and TOTP
secrets are never selected into MCP responses.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from ..exceptions import NotFound, UpstreamUnavailable
from ..audit import sanitise

_RESELLER_PUBLIC = (
    "id", "username", "enabled", "expires_at", "max_peers", "parent_id",
    "creation_fee_toman", "approval_status", "approved_at", "created_at",
)


def _ro_connect(path: str) -> sqlite3.Connection:
    p = Path(path)
    if not p.exists():
        raise UpstreamUnavailable("Reseller database is not available on this host.")
    db = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    return db


def _pick(row: sqlite3.Row, fields: tuple[str, ...]) -> dict:
    out = {}
    for f in fields:
        if f in row.keys():
            out[f] = row[f]
    if "enabled" in out:
        out["enabled"] = bool(out["enabled"])
    return out


class ResellerReadService:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def _db(self) -> sqlite3.Connection:
        return _ro_connect(self.db_path)

    def list_resellers(self, limit: int = 100) -> dict:
        limit = max(1, min(int(limit), 500))
        with closing(self._db()) as db:
            rows = db.execute(
                "SELECT * FROM resellers WHERE deleted_at IS NULL ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            peer_counts = {
                r["reseller_id"]: int(r["c"])
                for r in db.execute("SELECT reseller_id, count(*) AS c FROM reseller_peers GROUP BY reseller_id").fetchall()
            }
        resellers = []
        for row in rows:
            item = _pick(row, _RESELLER_PUBLIC)
            item["peer_count"] = peer_counts.get(row["id"], 0)
            resellers.append(item)
        return {"resellers": sanitise(resellers)}

    def get_reseller(self, reseller_id: int) -> dict:
        with closing(self._db()) as db:
            row = db.execute(
                "SELECT * FROM resellers WHERE id=? AND deleted_at IS NULL", (int(reseller_id),)
            ).fetchone()
            if row is None:
                raise NotFound("Reseller not found.")
            item = _pick(row, _RESELLER_PUBLIC)
            item["peer_count"] = int(
                db.execute("SELECT count(*) FROM reseller_peers WHERE reseller_id=?", (int(reseller_id),)).fetchone()[0]
            )
            children = db.execute(
                "SELECT id, username, enabled, expires_at FROM resellers WHERE parent_id=? AND deleted_at IS NULL ORDER BY id",
                (int(reseller_id),),
            ).fetchall()
        item["children"] = [dict(c) for c in children]
        return {"reseller": sanitise(item)}

    def reseller_balance(self, reseller_id: int) -> dict:
        """Balance view from the reseller store's own credit logic inputs.

        The canonical credit check lives in `ResellerStore.credit()`; this
        read-only view reports the stored limits/expiry used by that logic
        without modifying anything. `creation_fee_toman` is the fee charged
        at account creation (product default 5,000,000 Toman).
        """
        with closing(self._db()) as db:
            row = db.execute(
                "SELECT id, username, enabled, expires_at, max_peers, creation_fee_toman FROM resellers "
                "WHERE id=? AND deleted_at IS NULL",
                (int(reseller_id),),
            ).fetchone()
            if row is None:
                raise NotFound("Reseller not found.")
            peer_count = int(
                db.execute("SELECT count(*) FROM reseller_peers WHERE reseller_id=?", (int(reseller_id),)).fetchone()[0]
            )
        return {
            "reseller_id": int(reseller_id),
            "username": row["username"],
            "enabled": bool(row["enabled"]),
            "expires_at": row["expires_at"],
            "max_peers": row["max_peers"],
            "peer_count": peer_count,
            "creation_fee_toman": row["creation_fee_toman"],
            "currency": "toman",
        }

    def reseller_activity(self, reseller_id: int, limit: int = 100) -> dict:
        limit = max(1, min(int(limit), 500))
        with closing(self._db()) as db:
            exists = db.execute(
                "SELECT 1 FROM resellers WHERE id=? AND deleted_at IS NULL", (int(reseller_id),)
            ).fetchone()
            if exists is None:
                raise NotFound("Reseller not found.")
            audit = db.execute(
                "SELECT id, action, actor, created_at FROM reseller_audit WHERE reseller_id=? ORDER BY id DESC LIMIT ?",
                (int(reseller_id), limit),
            ).fetchall()
            ops = db.execute(
                "SELECT id, request_id, state, peer_id, created_at FROM reseller_operations WHERE reseller_id=? ORDER BY id DESC LIMIT ?",
                (int(reseller_id), limit),
            ).fetchall()
        return {
            "reseller_id": int(reseller_id),
            "audit": [dict(r) for r in audit],
            "operations": [dict(r) for r in ops],
        }

    def reseller_peers(self, reseller_id: int, limit: int = 200) -> dict:
        limit = max(1, min(int(limit), 1000))
        with closing(self._db()) as db:
            exists = db.execute(
                "SELECT 1 FROM resellers WHERE id=? AND deleted_at IS NULL", (int(reseller_id),)
            ).fetchone()
            if exists is None:
                raise NotFound("Reseller not found.")
            rows = db.execute(
                "SELECT peer_id, public_key, created_at FROM reseller_peers WHERE reseller_id=? ORDER BY peer_id DESC LIMIT ?",
                (int(reseller_id), limit),
            ).fetchall()
        return {"reseller_id": int(reseller_id), "peers": [dict(r) for r in rows]}
