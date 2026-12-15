"""Tiny async-safe TTL cache used by the live data clients."""

import asyncio
import time
from typing import Any, Awaitable, Callable, Dict, Tuple


class TTLCache:
    def __init__(self) -> None:
        self._data: Dict[str, Tuple[float, Any]] = {}
        self._locks: Dict[str, asyncio.Lock] = {}

    def get(self, key: str):
        item = self._data.get(key)
        if item and item[0] > time.monotonic():
            return item[1]
        return None

    def set(self, key: str, value: Any, ttl: float) -> None:
        self._data[key] = (time.monotonic() + ttl, value)

    async def get_or_load(self, key: str, ttl: float, loader: Callable[[], Awaitable[Any]]):
        hit = self.get(key)
        if hit is not None:
            return hit
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            hit = self.get(key)
            if hit is not None:
                return hit
            value = await loader()
            self.set(key, value, ttl)
            return value

    def clear(self) -> None:
        self._data.clear()
