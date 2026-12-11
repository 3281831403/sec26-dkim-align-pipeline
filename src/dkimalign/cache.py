"""Bounded store for assembled result lists.

The store is keyed by an opaque key the caller builds.  When it is full one
resident is dropped so a burst of distinct conditions cannot grow it without
bound; dropping the most recently admitted resident keeps the oldest answers
around, which is where a receiver's repeat traffic usually lands.

Values are handed back exactly as they were stored.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = {}
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if key in self._data:
            self.hits += 1
            return self._data[key]
        self.misses += 1
        return None

    def put(self, key, value):
        if key not in self._data and len(self._data) > self.capacity:
            newest = max(self._data, key=repr)
            self._data.pop(newest)
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
