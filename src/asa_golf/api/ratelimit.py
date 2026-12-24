"""Rate limiting: a token bucket per identity (user or client address) and request class.

A bucket holds up to `burst` requests and refills at `requests / period_seconds` per second, so short bursts are
allowed and the average is capped. The key is the class and the identity only, never the URL or its query string,
so changing parameters cannot bypass a limit. Classes and limits are in `asa_golf.api.settings`.

Buckets live in this process's memory. Several instances behind a load balancer each enforce their share of every
limit (RateLimitSettings.instances); a shared store can replace MemoryRateLimitStore without other changes
(docs/decisions/ADR-004-rate-limiting.md).
"""

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from fastapi import Response

from .errors import ApiError
from .settings import Rate, RateClass, RateLimitSettings


@dataclass(frozen=True)
class Decision:
    allowed: bool
    remaining: int
    retry_after: float  # seconds until the next request would be allowed; 0 when allowed


class RateLimitStore(Protocol):
    def take(self, key: str, rate: Rate, consume: bool) -> Decision: ...

    def __len__(self) -> int: ...


class MemoryRateLimitStore:
    """Buckets in memory, at most `max_keys` of them; the least recently used bucket is dropped first."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_keys: int = 10_000):
        self._clock, self._max_keys = clock, max_keys
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()  # sync routes run in a thread pool

    def take(self, key: str, rate: Rate, consume: bool) -> Decision:
        now = self._clock()
        with self._lock:
            tokens, updated = self._buckets.pop(key, (float(rate.burst), now))
            tokens = min(float(rate.burst), tokens + max(0.0, now - updated) * rate.per_second)
            allowed = tokens >= 1.0
            if allowed and consume:
                tokens -= 1.0
            self._buckets[key] = (tokens, now)
            while len(self._buckets) > self._max_keys:
                self._buckets.popitem(last=False)
        return Decision(allowed, math.floor(tokens), 0.0 if allowed else (1.0 - tokens) / rate.per_second)

    def __len__(self) -> int:
        return len(self._buckets)


def too_many_requests(rate: Rate, decision: Decision) -> ApiError:
    seconds = max(1, math.ceil(decision.retry_after))
    return ApiError(429, "rate_limited", f"too many requests; retry after {seconds} s", headers={
        "Retry-After": str(seconds), "X-RateLimit-Limit": str(rate.requests), "X-RateLimit-Remaining": "0"})


class RateLimiter:
    def __init__(self, settings: RateLimitSettings, store: RateLimitStore | None = None):
        self.settings = settings
        self.store: RateLimitStore = store if store is not None else MemoryRateLimitStore()

    def _take(self, rate_class: RateClass, identity: str, consume: bool) -> tuple[Rate, Decision] | None:
        if not self.settings.enabled:
            return None
        rate = self.settings.rate(rate_class)
        return rate, self.store.take(f"{rate_class}:{identity}", rate, consume)

    def enforce(self, rate_class: RateClass, identity: str, response: Response | None = None) -> None:
        """Count one request; refuse it with 429 when the bucket is empty."""
        taken = self._take(rate_class, identity, consume=True)
        if taken is None:
            return
        rate, decision = taken
        if not decision.allowed:
            raise too_many_requests(rate, decision)
        if response is not None:
            response.headers["X-RateLimit-Limit"] = str(rate.requests)
            response.headers["X-RateLimit-Remaining"] = str(decision.remaining)

    def ensure_available(self, rate_class: RateClass, identity: str) -> None:
        """Refuse with 429 when the bucket is empty, without counting this request."""
        taken = self._take(rate_class, identity, consume=False)
        if taken is not None and not taken[1].allowed:
            raise too_many_requests(*taken)

    def record(self, rate_class: RateClass, identity: str) -> None:
        """Count one event (for example a rejected token) without refusing anything now."""
        self._take(rate_class, identity, consume=True)
