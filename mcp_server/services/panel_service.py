"""Access to the existing WG Portal panel HTTP API + host monitoring.

The panel (`app.py`) already exposes authenticated JSON endpoints used by
the Telegram bots (`/api/peers`, `/api/stats`, `/api/nodes`, …). MCP calls
them over loopback with the server-side panel API key — the key itself is
never exposed to AI clients. Peer responses are filtered to public
metadata; private keys are stripped defensively even if the panel changes.

Server-resource tools read `/proc` + `psutil` (already a panel dependency)
on the MCP host itself and never execute shell commands.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import httpx

from ..audit import sanitise
from ..exceptions import NotFound, UpstreamUnavailable

_PEER_PUBLIC_FIELDS = (
    "id", "name", "public_key", "address", "address_host", "status",
    "iface_id", "allowed_ips", "endpoint", "data_limit_value",
    "data_limit_unit", "time_limit_days", "unlimited", "expires_at",
    "used_bytes_total", "created_at", "phone_number", "telegram_id",
)


def _public_peer(item: dict) -> dict:
    if not isinstance(item, dict):
        return {}
    out = {f: item[f] for f in _PEER_PUBLIC_FIELDS if f in item}
    # Defensive: never forward secret-shaped fields.
    for forbidden in ("private_key", "password", "secret", "api_key", "token"):
        out.pop(forbidden, None)
    return sanitise(out)


class PanelApiService:
    def __init__(self, base_url: str, api_key: str = "", timeout_sec: float = 10.0):
        self.base_url = (base_url or "http://127.0.0.1:8000").rstrip("/")
        self.api_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec

    def _headers(self) -> dict:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            with httpx.Client(timeout=self.timeout_sec) as client:
                resp = client.get(f"{self.base_url}{path}", headers=self._headers(), params=params)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable("Panel API is unreachable from the MCP server.") from exc
        if resp.status_code == 404:
            raise NotFound("Panel resource not found.")
        if resp.status_code in (401, 403):
            raise UpstreamUnavailable("Panel API rejected the MCP server credentials.")
        if resp.status_code >= 400:
            raise UpstreamUnavailable(f"Panel API returned HTTP {resp.status_code}.")
        try:
            data = resp.json()
        except ValueError as exc:
            raise UpstreamUnavailable("Panel API returned a non-JSON response.") from exc
        return data if isinstance(data, dict) else {"data": data}

    def _post(self, path: str, payload: dict | None = None) -> dict:
        try:
            with httpx.Client(timeout=self.timeout_sec) as client:
                resp = client.post(
                    f"{self.base_url}{path}", headers=self._headers(), json=payload or {}
                )
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable("Panel API is unreachable from the MCP server.") from exc
        if resp.status_code == 404:
            raise NotFound("Panel resource not found.")
        if resp.status_code in (401, 403):
            raise UpstreamUnavailable("Panel API rejected the MCP server credentials.")
        if resp.status_code >= 400:
            raise UpstreamUnavailable(f"Panel API returned HTTP {resp.status_code}.")
        try:
            data = resp.json()
        except ValueError:
            return {"ok": True, "status_code": resp.status_code}
        return data if isinstance(data, dict) else {"data": data}

    # -- peers ---------------------------------------------------------------
    def list_peers(self) -> dict:
        data = self._get("/api/peers")
        raw = data.get("peers") or data.get("data") or []
        peers = [_public_peer(p) for p in raw if isinstance(p, dict)]
        return {"peers": peers, "count": len(peers)}

    def get_peer(self, peer_id: int) -> dict:
        # The panel exposes peer lists + per-peer logs; fetch the list and
        # select server-side so no undocumented endpoint is invented.
        data = self.list_peers()
        for peer in data["peers"]:
            if int(peer.get("id") or 0) == int(peer_id):
                return {"peer": peer}
        raise NotFound("Peer not found.")

    def peer_usage(self, peer_id: int) -> dict:
        peer = self.get_peer(peer_id)["peer"]
        used = peer.get("used_bytes_total") or 0
        limit_value = peer.get("data_limit_value")
        unit = peer.get("data_limit_unit") or "Mi"
        if peer.get("unlimited") or not limit_value:
            limit_bytes = None
        else:
            mult = 1024**2 if unit == "Mi" else 1024**3
            limit_bytes = int(limit_value) * mult
        return {
            "peer_id": int(peer_id),
            "used_bytes": int(used),
            "limit_bytes": limit_bytes,
            "remaining_bytes": (limit_bytes - int(used)) if limit_bytes is not None else None,
            "unlimited": bool(peer.get("unlimited")),
            "status": peer.get("status"),
        }

    def wireguard_status(self) -> dict:
        try:
            stats = self._get("/api/stats")
        except UpstreamUnavailable:
            stats = {}
        conf_dir = Path(os.environ.get("WIREGUARD_CONF_PATH") or "/etc/wireguard")
        interfaces = []
        if conf_dir.exists():
            interfaces = sorted(p.stem for p in conf_dir.glob("*.conf"))
        return {
            "panel_stats": sanitise(stats),
            "interface_configs_found": len(interfaces),
            "interfaces": interfaces[:100],
            "note": "Interface names only; no keys or configs are exposed via MCP.",
        }

    def set_peer_enabled(self, peer_id: int, enabled: bool) -> dict:
        """Phase-2 write path (approval-gated, disabled by default)."""
        action = "enable" if enabled else "disable"
        return self._post(f"/api/peer/{int(peer_id)}/{action}", {})

    # -- nodes / servers -------------------------------------------------------
    def list_nodes(self) -> dict:
        try:
            data = self._get("/api/nodes")
        except (UpstreamUnavailable, NotFound):
            return {"nodes": [], "note": "Panel nodes endpoint unavailable; see host tools."}
        raw = data.get("nodes") or data.get("data") or []
        nodes = []
        for node in raw:
            if not isinstance(node, dict):
                continue
            nodes.append(
                sanitise(
                    {
                        k: node[k]
                        for k in ("id", "name", "base_url", "enabled", "last_seen")
                        if k in node
                    }
                )
            )
        return {"nodes": nodes, "count": len(nodes)}

    def node_health(self, node_id: int) -> dict:
        return sanitise(self._get(f"/api/nodes/{int(node_id)}/health"))


class HostMonitorService:
    """Read-only host metrics via /proc and psutil. No shell execution."""

    def resources(self) -> dict:
        out: dict = {"collected_at": int(time.time())}
        try:
            import psutil

            cpu = psutil.cpu_percent(interval=0.1)
            mem = psutil.virtual_memory()
            disk = psutil.disk_usage("/")
            net = psutil.net_io_counters()
            out.update(
                {
                    "cpu_percent": cpu,
                    "memory_percent": mem.percent,
                    "memory_used_bytes": int(mem.used),
                    "memory_total_bytes": int(mem.total),
                    "disk_percent": disk.percent,
                    "disk_used_bytes": int(disk.used),
                    "disk_total_bytes": int(disk.total),
                    "network_bytes_sent": int(net.bytes_sent) if net else None,
                    "network_bytes_recv": int(net.bytes_recv) if net else None,
                }
            )
        except Exception:
            # Fallback: /proc parsing only.
            try:
                load = Path("/proc/loadavg").read_text().split()
                out["loadavg_1m"] = float(load[0])
            except (OSError, ValueError, IndexError):
                pass
            try:
                meminfo = Path("/proc/meminfo").read_text()
                fields = {}
                for line in meminfo.splitlines():
                    parts = line.split()
                    if len(parts) >= 2:
                        fields[parts[0].rstrip(":")] = int(parts[1]) * 1024
                total = fields.get("MemTotal")
                available = fields.get("MemAvailable")
                if total and available is not None:
                    out["memory_total_bytes"] = total
                    out["memory_used_bytes"] = total - available
                    out["memory_percent"] = round((total - available) * 100 / total, 2)
            except (OSError, ValueError):
                pass
        return out

    def wireguard_service_status(self) -> dict:
        """Presence check only — no systemctl/shell execution via MCP."""
        conf_dir = Path(os.environ.get("WIREGUARD_CONF_PATH") or "/etc/wireguard")
        configs = sorted(p.name for p in conf_dir.glob("*.conf")) if conf_dir.exists() else []
        return {
            "config_dir_exists": conf_dir.exists(),
            "interface_config_files": len(configs),
            "interfaces": [c[:-5] if c.endswith(".conf") else c for c in configs][:100],
            "note": "Status is inferred from config presence; deep service control stays in the panel/node agent.",
        }
