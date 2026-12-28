"""Typed errors for the WG Portal MCP server.

Error messages returned to AI clients are deliberately generic: they never
include stack traces, SQL, file paths on the server, or secret material.
"""
from __future__ import annotations


class McpError(Exception):
    """Base error with a stable machine-readable code."""

    code = "mcp_error"
    status = 400

    def __init__(self, message: str = "", *, code: str | None = None, status: int | None = None):
        super().__init__(message or self.code)
        if code:
            self.code = code
        if status:
            self.status = status

    def to_dict(self) -> dict:
        return {"error": self.code, "message": str(self)}


class AuthenticationError(McpError):
    code = "unauthorized"
    status = 401


class PermissionDenied(McpError):
    code = "permission_denied"
    status = 403


class ApprovalRequired(McpError):
    code = "approval_required"
    status = 403


class RateLimited(McpError):
    code = "rate_limited"
    status = 429


class ValidationError(McpError):
    code = "validation_error"
    status = 400


class NotFound(McpError):
    code = "not_found"
    status = 404


class UpstreamUnavailable(McpError):
    code = "upstream_unavailable"
    status = 503
