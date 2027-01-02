"""
Per-agent rate limiting middleware.

Uses a sliding window counter per caller principal, the one whose signed
request the admission core admitted. Disabled by default.
Enable via PROVISIONING_ENABLE_RATE_LIMITING=true and configure
PROVISIONING_RATE_LIMIT_REQUESTS_PER_MINUTE.
"""

import logging
import time
from collections import defaultdict
from collections.abc import MutableMapping

from fastapi import Request, status
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted
from market_authenticated_requests.application import ADMITTED_KEY
from market_identity import principal_text
from starlette.middleware.base import BaseHTTPMiddleware


logger = logging.getLogger(__name__)


class SlidingWindowCounter:
    """Simple in-memory sliding window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: MutableMapping[str, list[float]] = defaultdict(list)

    def is_allowed(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        self._requests[key] = [ts for ts in self._requests[key] if ts > cutoff]
        if len(self._requests[key]) >= self.max_requests:
            return False
        self._requests[key].append(now)
        return True

    def remaining(self, key: str) -> int:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        current = sum(1 for ts in self._requests.get(key, []) if ts > cutoff)
        return max(0, self.max_requests - current)


class AgentRateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limits POST requests per admitted caller principal using a sliding window."""

    def __init__(self, app, enabled: bool = False, max_requests: int = 30):
        super().__init__(app)
        self.enabled = enabled
        self.limiter = SlidingWindowCounter(max_requests=max_requests)

    async def dispatch(self, request: Request, call_next):
        if not self.enabled or request.method != "POST":
            return await call_next(request)

        admitted = request.scope.get("state", {}).get(ADMITTED_KEY)
        if not isinstance(admitted, Admitted):
            return await call_next(request)
        agent_id = principal_text(admitted.request.principal)

        if not self.limiter.is_allowed(agent_id):
            remaining = self.limiter.remaining(agent_id)
            logger.warning("Rate limit exceeded for agent %s", agent_id)
            # Answered here: the framework turns an exception into a response beneath
            # the middlewares, so one raised by a middleware is a server error.
            return JSONResponse(
                {"detail": "Rate limit exceeded. Try again later."},
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={
                    "X-RateLimit-Remaining": str(remaining),
                    "Retry-After": "60",
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(self.limiter.remaining(agent_id))
        return response
