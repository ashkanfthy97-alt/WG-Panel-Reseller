"""Tool registration for the WG Portal MCP server.

Every tool goes through `invoke()`: authenticate (principal supplied by the
transport layer or dev identity) -> authorize (permission registry) ->
rate-limit -> audit -> execute -> sanitise. A tool that is not in the
permission registry cannot run.
"""
from __future__ import annotations

from typing import Any, Callable

from ..audit import AuditLog, sanitise
from ..exceptions import McpError
from ..middleware.authorization import RateLimiter, authorize_tool
from ..permissions import TOOL_POLICIES


class ToolRuntime:
    def __init__(self, *, audit: AuditLog, configured_permissions, rate_limiter: RateLimiter):
        self.audit = audit
        self.configured_permissions = configured_permissions
        self.rate_limiter = rate_limiter

    def invoke(self, identity: str, tool_name: str, args: dict, fn: Callable[[], Any]) -> Any:
        if not identity:
            self.audit.record(identity="<missing>", tool=tool_name, decision="denied", args=args, error_code="unauthorized")
            raise McpError("Unauthenticated.", code="unauthorized", status=401)
        try:
            authorize_tool(identity, tool_name, self.configured_permissions)
            self.rate_limiter.check(identity)
        except McpError as exc:
            self.audit.record(
                identity=identity, tool=tool_name, decision="denied", args=args,
                result_status="denied", error_code=exc.code,
            )
            raise
        policy = TOOL_POLICIES[tool_name]
        try:
            result = fn()
        except McpError as exc:
            self.audit.record(
                identity=identity, tool=tool_name, decision="allowed", args=args,
                result_status="error", error_code=exc.code,
            )
            raise
        except Exception as exc:  # never leak internals to clients
            self.audit.record(
                identity=identity, tool=tool_name, decision="allowed", args=args,
                result_status="error", error_code="internal_error",
            )
            raise McpError("Internal error while executing the tool.", code="internal_error", status=500) from exc
        self.audit.record(
            identity=identity, tool=tool_name, decision="allowed", args=args,
            result_status=f"ok:{policy.risk.value}",
        )
        return sanitise(result)
