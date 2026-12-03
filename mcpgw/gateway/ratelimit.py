"""Token bucket rate limiter (süreç içi).

Anahtar: (çağıran sub, sunucu, kapsam). Kapsam '*' ise sunucu genelinde, araç adıysa
o araca özel limit. Politika değişince (limit değerleri farklıysa) bucket yeniden kurulur.
Birden fazla gateway replikasında ortak limit gerekirse aynı arayüz Redis ile uygulanır.
"""

import time
from dataclasses import dataclass

from mcpgw.common.models import RateLimit


@dataclass
class _Bucket:
    capacity: float
    rate: float  # token / sn
    tokens: float
    updated: float


class RateLimiter:
    def __init__(self, max_keys: int = 100_000) -> None:
        self._buckets: dict[tuple, _Bucket] = {}
        self._max_keys = max_keys

    def acquire(self, key: tuple, limit: RateLimit) -> tuple[bool, float]:
        """(izin, kaç sn sonra tekrar denenebilir)."""
        now = time.monotonic()
        capacity = float(limit.burst or limit.requests_per_minute)
        rate = limit.requests_per_minute / 60.0
        b = self._buckets.get(key)
        if b is None or b.capacity != capacity or b.rate != rate:
            if len(self._buckets) >= self._max_keys:
                self._buckets.clear()  # POC: basit bellek koruması
            b = self._buckets[key] = _Bucket(capacity, rate, capacity, now)
        b.tokens = min(b.capacity, b.tokens + (now - b.updated) * b.rate)
        b.updated = now
        if b.tokens >= 1:
            b.tokens -= 1
            return True, 0.0
        return False, (1 - b.tokens) / b.rate
