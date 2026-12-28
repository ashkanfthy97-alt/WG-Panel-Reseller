"""Authorization + rate limiting helpers (used by every tool wrapper)."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from ..exceptions import RateLimited
from ..permissions import authorize


class RateLimiter:
    """Fixed-window per-identity limiter (in-process, single MCP instance)."""

    def __init__(self, per_minute: int = 60):
        self.per_minute = max(1, int(per_minute))
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, identity: str) -> None:
        now = time.time()
        window_start = now - 60
        bucket = self._hits[identity]
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        if len(bucket) >= self.per_minute:
            raise RateLimited("Rate limit exceeded for this identity. Retry shortly.")
        bucket.append(now)


def authorize_tool(identity: str, tool_name: str, configured_permissions) -> None:
    authorize(identity, tool_name, configured_permissions)
