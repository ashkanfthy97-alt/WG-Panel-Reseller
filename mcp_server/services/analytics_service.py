"""Business analytics built only on measured store data.

Every number here comes from the commerce/reseller SQLite stores or the
panel API. Estimates are labelled as such and never mixed into measured
fields.
"""
from __future__ import annotations

import time

from .commerce_service import CommerceReadService
from .panel_service import HostMonitorService, PanelApiService
from .reseller_service import ResellerReadService


class AnalyticsService:
    def __init__(
        self,
        commerce: CommerceReadService,
        resellers: ResellerReadService,
        panel: PanelApiService,
        host: HostMonitorService,
    ):
        self.commerce = commerce
        self.resellers = resellers
        self.panel = panel
        self.host = host

    def business_dashboard(self) -> dict:
        commerce = self.commerce.dashboard()
        try:
            peer_count = self.panel.list_peers()["count"]
        except Exception:
            peer_count = None
        try:
            reseller_count = len(self.resellers.list_resellers(limit=500)["resellers"])
        except Exception:
            reseller_count = None
        return {
            "generated_at": int(time.time()),
            "commerce": commerce,
            "panel_peers": peer_count,
            "resellers": reseller_count,
            "currency": "toman",
            "data_note": "Measured values from production stores; pending provisioning/payment counts need human follow-up.",
        }

    def business_health(self) -> dict:
        dash = self.commerce.dashboard()
        totals = dash["dashboard"]
        signals = []
        if totals["pending_payments"] > 0:
            signals.append(f"{totals['pending_payments']} payment(s) await human review.")
        if totals["failed_provisioning"] > 0:
            signals.append(f"{totals['failed_provisioning']} provisioning job(s) failed/uncertain — inspect before retrying.")
        if not signals:
            signals.append("No pending payments or failed provisioning jobs detected.")
        return {
            "healthy": totals["failed_provisioning"] == 0,
            "signals": signals,
            "dashboard": totals,
            "generated_at": int(time.time()),
        }

    def customer_growth(self, days: int = 30) -> dict:
        days = max(1, min(int(days), 366))
        # Measured from commerce customers.created_at via the read service
        # is not exposed per-day; use order-backed daily series + totals so
        # nothing is fabricated. Label clearly.
        daily = self.commerce.daily_sales(days=days)
        total_customers = self.commerce.dashboard()["dashboard"]["total_customers"]
        return {
            "days": days,
            "total_customers_now": total_customers,
            "daily_active_order_revenue": daily["series"],
            "note": "Customer total is current measured state; daily series is revenue from active orders, not signups.",
        }

    def sales_performance(self, days: int = 30) -> dict:
        summary = self.commerce.revenue_summary()
        daily = self.commerce.daily_sales(days=days)
        return {"summary": summary, "daily": daily}

    def reseller_performance(self) -> dict:
        data = self.resellers.list_resellers(limit=500)
        resellers = data["resellers"]
        return {
            "reseller_count": len(resellers),
            "total_peers": sum(int(r.get("peer_count") or 0) for r in resellers),
            "resellers": resellers,
        }

    def peer_statistics(self) -> dict:
        peers = self.panel.list_peers()["peers"]
        by_status: dict[str, int] = {}
        total_used = 0
        for peer in peers:
            by_status[str(peer.get("status") or "unknown")] = by_status.get(str(peer.get("status") or "unknown"), 0) + 1
            total_used += int(peer.get("used_bytes_total") or 0)
        return {"peer_count": len(peers), "by_status": by_status, "total_used_bytes": total_used}

    def server_health(self) -> dict:
        return {
            "host": self.host.resources(),
            "wireguard": self.host.wireguard_service_status(),
            "generated_at": int(time.time()),
        }

    def daily_report(self) -> dict:
        return {
            "report": "daily",
            "generated_at": int(time.time()),
            "dashboard": self.business_dashboard(),
            "health": self.business_health(),
            "sales_30d": self.commerce.daily_sales(days=30),
        }

    def monthly_report(self) -> dict:
        return {
            "report": "monthly",
            "generated_at": int(time.time()),
            "dashboard": self.business_dashboard(),
            "health": self.business_health(),
            "sales_6m": self.commerce.monthly_sales(months=6),
            "resellers": self.reseller_performance(),
            "peers": self.peer_statistics(),
        }
