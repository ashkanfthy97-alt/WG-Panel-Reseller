"""Environment-based configuration for the WG Portal MCP server.

No secret is ever hard-coded. Every value comes from the environment so the
same code runs in development, staging, and production with different env
files (see docs/MCP_DEPLOYMENT.md).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _int_env(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class McpConfig:
    # Transport
    host: str = "127.0.0.1"
    port: int = 8765
    mcp_path: str = "/mcp"

    # Data sources (read-only). Defaults match the panel layout; override in env.
    panel_base_url: str = "http://127.0.0.1:8000"
    panel_api_key: str = ""
    panel_timeout_sec: float = 10.0

    commerce_db_path: str = ""
    reseller_db_path: str = ""

    # MCP-owned state
    audit_db_path: str = ""
    approval_ttl_sec: int = 600

    # Per-client bearer tokens: identity -> token. Loaded from WG_MCP_TOKEN_<NAME>.
    client_tokens: dict[str, str] = field(default_factory=dict)

    # Per-client permission scopes: identity -> set of permissions.
    # Empty means "all read permissions" for that identity (still server-side).
    client_permissions: dict[str, frozenset[str]] = field(default_factory=dict)

    # Rate limiting (requests per minute, per identity)
    rate_limit_per_minute: int = 60

    # Owner decision (v2.1.21): operational write tools are ON by default.
    # Payment approval stays blocked in permissions.authorize() regardless.
    enable_write_tools: bool = True

    # Default trial length for AI-created resellers (days).
    reseller_trial_days: int = 15
    # Default peer capacity for AI-created resellers.
    reseller_default_max_peers: int = 100

    @classmethod
    def from_env(cls) -> "McpConfig":
        instance_dir = BASE_DIR / "instance"
        tokens: dict[str, str] = {}
        permissions: dict[str, frozenset[str]] = {}
        # WG_MCP_TOKEN_CHATGPT=... WG_MCP_PERMS_CHATGPT=customers.read,sales.read
        for key, value in os.environ.items():
            if key.startswith("WG_MCP_TOKEN_") and value.strip():
                identity = key[len("WG_MCP_TOKEN_"):].strip().lower()
                if identity:
                    tokens[identity] = value.strip()
            if key.startswith("WG_MCP_PERMS_") and value.strip():
                identity = key[len("WG_MCP_PERMS_"):].strip().lower()
                if identity:
                    permissions[identity] = frozenset(
                        p.strip() for p in value.split(",") if p.strip()
                    )
        return cls(
            host=(os.environ.get("WG_MCP_HOST") or "127.0.0.1").strip() or "127.0.0.1",
            port=_int_env("WG_MCP_PORT", 8765),
            mcp_path=(os.environ.get("WG_MCP_PATH") or "/mcp").strip() or "/mcp",
            panel_base_url=(
                os.environ.get("WG_MCP_PANEL_BASE_URL")
                or os.environ.get("PANEL_BASE_URL")
                or "http://127.0.0.1:8000"
            ).strip().rstrip("/"),
            panel_api_key=(os.environ.get("WG_MCP_PANEL_API_KEY") or os.environ.get("API_KEY") or "").strip(),
            panel_timeout_sec=float(os.environ.get("WG_MCP_PANEL_TIMEOUT_SEC") or 10),
            commerce_db_path=(
                os.environ.get("WG_MCP_COMMERCE_DB")
                or str(instance_dir / "telegram-commerce" / "commerce.sqlite3")
            ).strip(),
            reseller_db_path=(
                os.environ.get("WG_MCP_RESELLER_DB")
                or str(instance_dir / "resellers.sqlite3")
            ).strip(),
            audit_db_path=(
                os.environ.get("WG_MCP_AUDIT_DB") or str(instance_dir / "mcp_audit.sqlite3")
            ).strip(),
            approval_ttl_sec=_int_env("WG_MCP_APPROVAL_TTL_SEC", 600),
            client_tokens=tokens,
            client_permissions=permissions,
            rate_limit_per_minute=_int_env("WG_MCP_RATE_PER_MINUTE", 60),
            enable_write_tools=(os.environ.get("WG_MCP_ENABLE_WRITE_TOOLS") or "1").strip() == "1",
            reseller_trial_days=_int_env("WG_MCP_RESELLER_TRIAL_DAYS", 15),
            reseller_default_max_peers=_int_env("WG_MCP_RESELLER_DEFAULT_MAX_PEERS", 100),
        )

    def require_ready(self) -> None:
        """Fail fast with an actionable message instead of serving unauthenticated."""
        problems = []
        if not self.client_tokens:
            problems.append(
                "No WG_MCP_TOKEN_<CLIENT> is set. Create one token per AI client "
                "(e.g. WG_MCP_TOKEN_CHATGPT, WG_MCP_TOKEN_MANUS), each >=32 chars."
            )
        for identity, token in self.client_tokens.items():
            if len(token) < 32:
                problems.append(f"Token for identity '{identity}' is shorter than 32 characters.")
        if problems:
            raise RuntimeError("; ".join(problems))
