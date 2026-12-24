"""Limitadores de taxa e cache TTL em memória (processo único)."""
import time
from collections import deque


class SlidingLimiter:
    """Limite por chave em janela deslizante (em memória; processo único)."""

    def __init__(self, limit, window):
        self.limit, self.window, self.hits = limit, window, {}

    def check(self, key, now=None):
        now = time.monotonic() if now is None else now
        q = self.hits.setdefault(key, deque())
        while q and now - q[0] > self.window:
            q.popleft()
        return len(q) < self.limit

    def hit(self, key, now=None):
        now = time.monotonic() if now is None else now
        self.hits.setdefault(key, deque()).append(now)
        if len(self.hits) > 20000:
            self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] <= self.window}

    def allow(self, key, now=None):
        ok = self.check(key, now)
        if ok:
            self.hit(key, now)
        return ok


class Limiter:
    def __init__(self, per_minute=120):
        self.per_minute, self.hits = per_minute, {}

    def allow(self, ip, now=None):
        now = time.monotonic() if now is None else now
        q = self.hits.setdefault(ip, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return False
        q.append(now)
        if len(self.hits) > 20000:
            self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] <= 60}
        return True


class Cache:
    def __init__(self, ttl=30):
        self.ttl, self.items = ttl, {}

    def get(self, key, now=None):
        hit = self.items.get(key)
        return hit[1] if hit and (time.monotonic() if now is None else now) - hit[0] < self.ttl else None

    def put(self, key, value, now=None):
        if len(self.items) > 500:
            self.items.clear()
        self.items[key] = (time.monotonic() if now is None else now, value)
