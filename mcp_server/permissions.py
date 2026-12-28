"""Permission model and risk classification for MCP tools.

Permissions are resolved server-side from the authenticated identity on
every invocation. A client can never widen its own scope by asking.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

# --- Permission scopes -------------------------------------------------------
CUSTOMERS_READ = "customers.read"
CUSTOMERS_WRITE = "customers.write"
SALES_READ = "sales.read"
PAYMENTS_READ = "payments.read"
PAYMENTS_REVIEW = "payments.review"
PAYMENTS_APPROVE = "payments.approve"
WIREGUARD_READ = "wireguard.read"
WIREGUARD_CREATE = "wireguard.create"
WIREGUARD_DISABLE = "wireguard.disable"
WIREGUARD_ENABLE = "wireguard.enable"
WIREGUARD_DELETE = "wireguard.delete"
RESELLERS_READ = "resellers.read"
RESELLERS_WRITE = "resellers.write"
SERVERS_READ = "servers.read"
SERVERS_ADMIN = "servers.admin"
ANALYTICS_READ = "analytics.read"

ALL_PERMISSIONS = frozenset(
    {
        CUSTOMERS_READ, CUSTOMERS_WRITE, SALES_READ, PAYMENTS_READ,
        PAYMENTS_REVIEW, PAYMENTS_APPROVE, WIREGUARD_READ, WIREGUARD_CREATE,
        WIREGUARD_DISABLE, WIREGUARD_ENABLE, WIREGUARD_DELETE,
        RESELLERS_READ, RESELLERS_WRITE, SERVERS_READ, SERVERS_ADMIN,
        ANALYTICS_READ,
    }
)

# Default scope for an authenticated identity with no explicit WG_MCP_PERMS_*:
# read-only business visibility, nothing mutating.
DEFAULT_READ_PERMISSIONS = frozenset(
    {
        CUSTOMERS_READ, SALES_READ, PAYMENTS_READ, WIREGUARD_READ,
        RESELLERS_READ, SERVERS_READ, ANALYTICS_READ,
    }
)


class Risk(Enum):
    LOW = "low"        # read-only
    MEDIUM = "medium"  # reversible modification
    HIGH = "high"      # destructive / financial / infrastructure-sensitive


@dataclass(frozen=True)
class ToolPolicy:
    """Declared policy for one MCP tool."""

    name: str
    permission: str
    risk: Risk = Risk.LOW


# Registry: tool name -> policy. Every registered tool MUST appear here;
# the test-suite fails if a tool is exposed without a declared policy.
TOOL_POLICIES: dict[str, ToolPolicy] = {}


def register_tool(name: str, permission: str, risk: Risk = Risk.LOW) -> ToolPolicy:
    policy = ToolPolicy(name=name, permission=permission, risk=risk)
    TOOL_POLICIES[name] = policy
    return policy


def permissions_for(identity: str, configured: dict[str, frozenset[str]] | None) -> frozenset[str]:
    if configured and identity in configured:
        return configured[identity]
    return DEFAULT_READ_PERMISSIONS


def authorize(identity: str, tool_name: str, configured: dict[str, frozenset[str]] | None) -> ToolPolicy:
    from .exceptions import PermissionDenied, ValidationError

    policy = TOOL_POLICIES.get(tool_name)
    if policy is None:
        raise ValidationError(f"Unknown tool policy for '{tool_name}'.")
    granted = permissions_for(identity, configured)
    if policy.permission not in granted:
        raise PermissionDenied(
            f"Identity '{identity}' lacks permission '{policy.permission}' for tool '{tool_name}'."
        )
    return policy
