"""Integration tests against synthetic commerce/reseller SQLite databases.

Schemas mirror the production stores (`portal_commerce_store.SCHEMA`,
`deploy/linux/reseller_store` v7) with fake data only — never production.
"""
from __future__ import annotations

import sqlite3
import time

import pytest

from mcp_server.services.commerce_service import CommerceReadService
from mcp_server.services.reseller_service import ResellerReadService


def _make_commerce(path):
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE customers(id INTEGER PRIMARY KEY, telegram_id INTEGER NOT NULL UNIQUE, first_name TEXT NOT NULL DEFAULT '',
          username TEXT NOT NULL DEFAULT '', suspended INTEGER NOT NULL DEFAULT 0, referral_code TEXT NOT NULL UNIQUE,
          referrer_id INTEGER, created_at INTEGER NOT NULL);
        CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, traffic_gb INTEGER, days INTEGER,
          devices INTEGER, price_toman INTEGER, active INTEGER, target TEXT, pricing TEXT, created_at INTEGER);
        CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, quote_id TEXT, status TEXT NOT NULL,
          snapshot TEXT NOT NULL, total_toman INTEGER NOT NULL, payment_method TEXT NOT NULL, payment_id INTEGER,
          created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
        CREATE TABLE payments(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, order_id INTEGER, kind TEXT NOT NULL,
          amount_toman INTEGER NOT NULL, status TEXT NOT NULL, destination_snapshot TEXT NOT NULL,
          receipt_reference TEXT, transaction_text TEXT, reviewer TEXT, reviewed_at INTEGER, reason TEXT,
          created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL);
        CREATE TABLE wallet_ledger(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, amount_toman INTEGER NOT NULL,
          kind TEXT NOT NULL, reference TEXT NOT NULL UNIQUE, reason TEXT NOT NULL, created_at INTEGER NOT NULL);
        CREATE TABLE subscriptions(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, order_id INTEGER UNIQUE,
          native_id INTEGER, status TEXT NOT NULL, snapshot TEXT, native_snapshot TEXT, trial INTEGER NOT NULL DEFAULT 0,
          created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
        CREATE TABLE provisioning_jobs(id INTEGER PRIMARY KEY, operation_id TEXT, order_id INTEGER, subscription_id INTEGER,
          status TEXT, spec TEXT, attempts INTEGER, error TEXT, created_at INTEGER, updated_at INTEGER);
        CREATE TABLE referral_rewards(referred_id INTEGER PRIMARY KEY, referrer_id INTEGER, order_id INTEGER UNIQUE,
          amount_toman INTEGER, created_at INTEGER);
        """
    )
    now = int(time.time())
    db.execute("INSERT INTO customers VALUES(1,111,'Ali','ali_shop',0,'REF1',NULL,?)", (now - 86400,))
    db.execute("INSERT INTO orders VALUES(1,1,NULL,'active','{}',500000,'card',1,?,?)", (now - 3600, now))
    db.execute("INSERT INTO orders VALUES(2,1,NULL,'pending_payment','{}',300000,'card',NULL,?,?)", (now - 1800, now))
    db.execute("INSERT INTO payments VALUES(1,1,1,'order',500000,'approved','{}','RCPT-1','','owner',?, '',?,?)", (now, now - 3600, now + 86400))
    db.execute("INSERT INTO payments VALUES(2,1,2,'order',300000,'pending_review','{}','RCPT-2','','',NULL,'',?,?)", (now - 900, now + 86400))
    db.execute("INSERT INTO wallet_ledger VALUES(1,1,200000,'topup','payment:1','topup',?)", (now,))
    db.execute("INSERT INTO subscriptions VALUES(1,1,1,42,'active','{}',NULL,0,?,?)", (now, now))
    db.commit()
    db.close()


def _make_reseller(path):
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE resellers(id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
          enabled INTEGER NOT NULL DEFAULT 1, expires_at INTEGER NOT NULL DEFAULT 0, max_peers INTEGER NOT NULL DEFAULT 100,
          interfaces TEXT NOT NULL DEFAULT '[]', auth_version INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL,
          parent_id INTEGER, creation_fee_toman INTEGER NOT NULL DEFAULT 5000000, approval_status TEXT NOT NULL DEFAULT 'approved',
          approved_at INTEGER, approved_by TEXT, deleted_at INTEGER);
        CREATE TABLE reseller_peers(peer_id INTEGER PRIMARY KEY, reseller_id INTEGER NOT NULL, public_key TEXT NOT NULL UNIQUE, created_at INTEGER NOT NULL);
        CREATE TABLE reseller_operations(id INTEGER PRIMARY KEY, reseller_id INTEGER, request_id TEXT, state TEXT, peer_id INTEGER, created_at INTEGER);
        CREATE TABLE reseller_audit(id INTEGER PRIMARY KEY, reseller_id INTEGER, action TEXT, actor TEXT, created_at INTEGER);
        """
    )
    now = int(time.time())
    db.execute("INSERT INTO resellers VALUES(1,'shop_one','HASHSECRET',1,?,50,'[]',1,?,NULL,5000000,'approved',?,'owner',NULL)", (now + 86400 * 30, now, now))
    db.execute("INSERT INTO reseller_peers VALUES(10,1,'PUBKEYEXAMPLE',?)", (now,))
    db.commit()
    db.close()


@pytest.fixture()
def commerce(tmp_path):
    path = tmp_path / "commerce.sqlite3"
    _make_commerce(str(path))
    return CommerceReadService(str(path))


@pytest.fixture()
def resellers(tmp_path):
    path = tmp_path / "reseller.sqlite3"
    _make_reseller(str(path))
    return ResellerReadService(str(path))


def test_dashboard_matches_production_definitions(commerce):
    dash = commerce.dashboard()["dashboard"]
    assert dash["total_customers"] == 1
    assert dash["revenue_toman"] == 500000  # active orders only
    assert dash["wallet_liabilities_toman"] == 200000
    assert dash["pending_payments"] == 1


def test_customer_search_and_activity(commerce):
    found = commerce.search_customers("ali_shop")
    assert found["customers"][0]["username"] == "ali_shop"
    activity = commerce.customer_activity(1)
    assert len(activity["orders"]) == 2
    detail = commerce.get_customer(1)
    assert detail["wallet_balance_toman"] == 200000
    assert "password" not in str(detail).lower()


def test_pending_payments_and_order_detail(commerce):
    pending = commerce.list_payments("pending_review")
    assert pending["payments"][0]["id"] == 2
    order = commerce.get_order(1)
    assert order["order"]["status"] == "active"
    assert order["payment"]["receipt_reference"] == "RCPT-1"


def test_reseller_reads_hide_secrets(resellers):
    listed = resellers.list_resellers()
    assert listed["resellers"][0]["username"] == "shop_one"
    assert "HASHSECRET" not in str(listed)
    assert "password_hash" not in str(listed)
    balance = resellers.reseller_balance(1)
    assert balance["creation_fee_toman"] == 5000000
    assert balance["peer_count"] == 1
