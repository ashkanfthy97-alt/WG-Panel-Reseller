"""Read-only access to the Telegram commerce store.

The commerce database (`commerce.sqlite3`, owned by
`portal_commerce_store.Store`) is opened read-only (`mode=ro`) with
parameterised queries only. Revenue definitions mirror
`CommerceService.admin_action('dashboard')` exactly:

- revenue_toman        = SUM(total_toman) over orders with status='active'
- wallet_liabilities   = SUM(amount_toman) over wallet_ledger
- pending payments     = payments with status='pending_review'

No business logic is duplicated for writes; write tools (Phase 2) will call
`CommerceService.admin_action` behind the approval workflow.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from ..exceptions import NotFound, UpstreamUnavailable
from ..audit import sanitise

_CUSTOMER_PUBLIC = ("id", "telegram_id", "first_name", "username", "suspended", "referral_code", "referrer_id", "created_at")
_ORDER_PUBLIC = ("id", "customer_id", "status", "total_toman", "payment_method", "payment_id", "created_at", "updated_at")
_PAYMENT_PUBLIC = ("id", "customer_id", "order_id", "kind", "amount_toman", "status", "receipt_reference", "reviewer", "reviewed_at", "reason", "created_at", "expires_at")


def _ro_connect(path: str) -> sqlite3.Connection:
    p = Path(path)
    if not p.exists():
        raise UpstreamUnavailable("Commerce database is not available on this host.")
    uri = f"file:{p}?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    return db


def _pick(row: sqlite3.Row, fields: tuple[str, ...]) -> dict:
    return {f: row[f] for f in fields if f in row.keys()}


def _limit(value: int, default: int = 50, maximum: int = 500) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = default
    return max(1, min(n, maximum))


class CommerceReadService:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def _db(self) -> sqlite3.Connection:
        return _ro_connect(self.db_path)

    # -- dashboard / sales ---------------------------------------------------
    def dashboard(self) -> dict:
        with closing(self._db()) as db:
            def count(table: str) -> int:
                return int(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])

            def scalar(sql: str) -> int:
                return int(db.execute(sql).fetchone()[0] or 0)

            totals = {
                "total_customers": count("customers"),
                "total_orders": count("orders"),
                "active_subscriptions": scalar("SELECT count(*) FROM subscriptions WHERE status='active'"),
                "trial_subscriptions": scalar("SELECT count(*) FROM subscriptions WHERE trial=1"),
                "pending_payments": scalar("SELECT count(*) FROM payments WHERE status='pending_review'"),
                "failed_provisioning": scalar("SELECT count(*) FROM provisioning_jobs WHERE status IN ('uncertain','failed')"),
                "wallet_liabilities_toman": scalar("SELECT coalesce(sum(amount_toman),0) FROM wallet_ledger"),
                "revenue_toman": scalar("SELECT coalesce(sum(total_toman),0) FROM orders WHERE status='active'"),
                "referral_rewards_toman": scalar("SELECT coalesce(sum(amount_toman),0) FROM referral_rewards"),
            }
        return {"dashboard": totals, **totals}

    def revenue_summary(self, start_ts: int = 0, end_ts: int = 0) -> dict:
        now = int(time.time())
        end_ts = end_ts or now
        with closing(self._db()) as db:
            row = db.execute(
                "SELECT coalesce(sum(total_toman),0) AS revenue, count(*) AS orders "
                "FROM orders WHERE status='active' AND created_at>=? AND created_at<=?",
                (start_ts, end_ts),
            ).fetchone()
            by_status = {
                r["status"]: int(r["c"])
                for r in db.execute("SELECT status, count(*) AS c FROM orders GROUP BY status").fetchall()
            }
        return {
            "start_ts": start_ts, "end_ts": end_ts,
            "revenue_toman": int(row["revenue"]), "active_orders": int(row["orders"]),
            "orders_by_status": by_status, "currency": "toman",
        }

    def daily_sales(self, days: int = 30) -> dict:
        days = max(1, min(int(days), 366))
        with closing(self._db()) as db:
            rows = db.execute(
                "SELECT date(created_at,'unixepoch') AS day, coalesce(sum(total_toman),0) AS revenue, count(*) AS orders "
                "FROM orders WHERE status='active' AND created_at>=strftime('%s','now')-? GROUP BY day ORDER BY day",
                (days * 86400,),
            ).fetchall()
        return {"days": days, "series": [dict(r) for r in rows]}

    def monthly_sales(self, months: int = 6) -> dict:
        months = max(1, min(int(months), 24))
        with closing(self._db()) as db:
            rows = db.execute(
                "SELECT strftime('%Y-%m',created_at,'unixepoch') AS month, coalesce(sum(total_toman),0) AS revenue, count(*) AS orders "
                "FROM orders WHERE status='active' AND created_at>=strftime('%s','now','start of month')-? GROUP BY month ORDER BY month",
                ((months - 1) * 30 * 86400,),
            ).fetchall()
        return {"months": months, "series": [dict(r) for r in rows]}

    # -- customers -----------------------------------------------------------
    def list_customers(self, limit: int = 50, offset: int = 0) -> dict:
        limit = _limit(limit)
        offset = max(0, int(offset))
        with closing(self._db()) as db:
            rows = db.execute(
                "SELECT * FROM customers ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()
            sub_counts = {
                r["customer_id"]: int(r["c"])
                for r in db.execute("SELECT customer_id, count(*) AS c FROM subscriptions GROUP BY customer_id").fetchall()
            }
        customers = []
        for row in rows:
            item = _pick(row, _CUSTOMER_PUBLIC)
            item["subscription_count"] = sub_counts.get(row["id"], 0)
            customers.append(item)
        return {"customers": sanitise(customers), "limit": limit, "offset": offset}

    def get_customer(self, customer_id: int) -> dict:
        with closing(self._db()) as db:
            row = db.execute("SELECT * FROM customers WHERE id=?", (int(customer_id),)).fetchone()
            if row is None:
                raise NotFound("Customer not found.")
            subs = db.execute(
                "SELECT id, status, trial, native_id, created_at, updated_at FROM subscriptions WHERE customer_id=? ORDER BY id DESC",
                (int(customer_id),),
            ).fetchall()
            txns = db.execute(
                "SELECT id, amount_toman, kind, reason, created_at FROM wallet_ledger WHERE customer_id=? ORDER BY id DESC LIMIT 100",
                (int(customer_id),),
            ).fetchall()
            balance = db.execute(
                "SELECT coalesce(sum(amount_toman),0) FROM wallet_ledger WHERE customer_id=?", (int(customer_id),)
            ).fetchone()[0]
        return {
            "customer": sanitise(_pick(row, _CUSTOMER_PUBLIC)),
            "wallet_balance_toman": int(balance),
            "subscriptions": [dict(r) for r in subs],
            "transactions": [dict(r) for r in txns],
        }

    def search_customers(self, query: str, limit: int = 50) -> dict:
        needle = (query or "").strip()
        if not needle:
            return self.list_customers(limit=limit)
        limit = _limit(limit)
        with closing(self._db()) as db:
            rows = db.execute(
                "SELECT * FROM customers WHERE CAST(id AS TEXT)=? OR telegram_id=? OR username LIKE ? OR first_name LIKE ? "
                "ORDER BY id DESC LIMIT ?",
                (needle, needle, f"%{needle}%", f"%{needle}%", limit),
            ).fetchall()
        return {"customers": sanitise([_pick(r, _CUSTOMER_PUBLIC) for r in rows]), "query": needle}

    def customer_activity(self, customer_id: int, limit: int = 100) -> dict:
        limit = _limit(limit, default=100)
        with closing(self._db()) as db:
            exists = db.execute("SELECT 1 FROM customers WHERE id=?", (int(customer_id),)).fetchone()
            if exists is None:
                raise NotFound("Customer not found.")
            orders = db.execute(
                "SELECT id, status, total_toman, created_at FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT ?",
                (int(customer_id), limit),
            ).fetchall()
            payments = db.execute(
                "SELECT id, kind, amount_toman, status, created_at FROM payments WHERE customer_id=? ORDER BY id DESC LIMIT ?",
                (int(customer_id), limit),
            ).fetchall()
        return {
            "customer_id": int(customer_id),
            "orders": [dict(r) for r in orders],
            "payments": [dict(r) for r in payments],
        }

    # -- orders ----------------------------------------------------------------
    def list_orders(self, status: str = "", limit: int = 50, offset: int = 0) -> dict:
        limit = _limit(limit)
        offset = max(0, int(offset))
        with closing(self._db()) as db:
            if status:
                rows = db.execute(
                    "SELECT * FROM orders WHERE status=? ORDER BY id DESC LIMIT ? OFFSET ?",
                    (status, limit, offset),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM orders ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
                ).fetchall()
        return {"orders": sanitise([_pick(r, _ORDER_PUBLIC) for r in rows]), "status": status or "all"}

    def get_order(self, order_id: int) -> dict:
        with closing(self._db()) as db:
            row = db.execute("SELECT * FROM orders WHERE id=?", (int(order_id),)).fetchone()
            if row is None:
                raise NotFound("Order not found.")
            payment = None
            if row["payment_id"]:
                prow = db.execute("SELECT * FROM payments WHERE id=?", (row["payment_id"],)).fetchone()
                if prow is not None:
                    payment = sanitise(_pick(prow, _PAYMENT_PUBLIC))
        return {"order": sanitise(_pick(row, _ORDER_PUBLIC)), "payment": payment}

    def search_orders(self, query: str, limit: int = 50) -> dict:
        needle = (query or "").strip()
        limit = _limit(limit)
        if not needle:
            return self.list_orders(limit=limit)
        with closing(self._db()) as db:
            rows = db.execute(
                "SELECT * FROM orders WHERE CAST(id AS TEXT)=? OR CAST(customer_id AS TEXT)=? OR status=? ORDER BY id DESC LIMIT ?",
                (needle, needle, needle, limit),
            ).fetchall()
        return {"orders": sanitise([_pick(r, _ORDER_PUBLIC) for r in rows]), "query": needle}

    # -- payments (read-only in v1) --------------------------------------------
    def list_payments(self, status: str = "pending_review", limit: int = 50) -> dict:
        limit = _limit(limit)
        with closing(self._db()) as db:
            if status == "all":
                rows = db.execute("SELECT * FROM payments ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM payments WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit)
                ).fetchall()
        return {"payments": sanitise([_pick(r, _PAYMENT_PUBLIC) for r in rows]), "status": status}

    def get_payment(self, payment_id: int) -> dict:
        with closing(self._db()) as db:
            row = db.execute("SELECT * FROM payments WHERE id=?", (int(payment_id),)).fetchone()
            if row is None:
                raise NotFound("Payment not found.")
        return {"payment": sanitise(_pick(row, _PAYMENT_PUBLIC))}

    def payment_history(self, customer_id: int = 0, limit: int = 100) -> dict:
        limit = _limit(limit, default=100)
        with closing(self._db()) as db:
            if customer_id:
                rows = db.execute(
                    "SELECT * FROM payments WHERE customer_id=? ORDER BY id DESC LIMIT ?",
                    (int(customer_id), limit),
                ).fetchall()
            else:
                rows = db.execute("SELECT * FROM payments ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return {"payments": sanitise([_pick(r, _PAYMENT_PUBLIC) for r in rows])}
