"""MiniCache core engine.

A thread-safe, in-memory LRU cache with optional per-key TTL expiration.

Design
------
- HashMap (`dict[str, Node]`) gives O(1) average key -> node lookup.
- A doubly linked list gives O(1) reordering (move-to-front) and O(1)
  eviction of the least-recently-used node, because we always have a
  direct pointer to the node -- no scanning required.
- Two sentinel nodes (HEAD, TAIL) remove all the "is this the first/last
  node" edge cases from insert/remove logic.

    HEAD <-> MRU ... LRU <-> TAIL

- A single `threading.RLock` protects all mutations of the HashMap and
  the linked list. RLock (not Lock) is used because some internal
  methods call other locking methods on the same thread (e.g. `get()`
  calls `delete()`-like cleanup while already holding the lock); a
  plain Lock would deadlock in that case.

This module has zero dependency on FastAPI -- it can be imported and
used standalone, e.g.:

    cache = MiniCache(capacity=3)
    cache.set("a", "hello")
    cache.get("a")
    cache.delete("a")
"""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

from app.cache.node import Node


class MiniCache:
    """Thread-safe LRU cache with TTL support.

    Complexity (average case):
        get, set, delete, move-to-MRU, eviction -> O(1)
        This holds because every operation reaches its target node via a
        single dict lookup and then does a constant number of pointer
        rewires on the linked list -- there is never a scan.

        The periodic TTL cleanup sweep is O(N) per cycle (N = number of
        entries), since it must inspect every entry to find expired ones.
        See README "TTL Design" for the trade-off discussion.
    """

    def __init__(self, capacity: int, cleanup_interval: float = 1.0) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be a positive integer")
        if cleanup_interval <= 0:
            raise ValueError("cleanup_interval must be positive")

        self.capacity = capacity
        self.cleanup_interval = cleanup_interval

        self._lock = threading.RLock()
        self._map: dict[str, Node] = {}

        # Sentinel nodes simplify the linked list logic: real nodes always
        # sit strictly between _head and _tail, so no operation ever needs
        # to special-case "empty list" or "single node".
        self._head = Node(key=None)
        self._tail = Node(key=None)
        self._head.next = self._tail
        self._tail.prev = self._head

        self._hits = 0
        self._misses = 0

        self._cleanup_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set(self, key: str, value: Any, ttl_seconds: Optional[float] = None) -> None:
        """Insert or update a key.

        New key: create Node -> insert into HashMap -> insert at HEAD.
        Existing key: update value/expiration -> move to HEAD.
        If capacity is exceeded after insertion, evict the LRU (TAIL) node.
        """
        if not key:
            raise ValueError("key cannot be empty")
        if ttl_seconds is not None and ttl_seconds < 0:
            raise ValueError("ttl_seconds cannot be negative")

        expire_at = time.monotonic() + ttl_seconds if ttl_seconds is not None else None

        with self._lock:
            node = self._map.get(key)
            if node is not None:
                node.value = value
                node.expire_at = expire_at
                self._move_to_head(node)
                return

            node = Node(key=key, value=value, expire_at=expire_at)
            self._map[key] = node
            self._insert_at_head(node)

            if len(self._map) > self.capacity:
                self._evict_lru()

    def get(self, key: str) -> Optional[Any]:
        """Return the value for `key`, or None if missing/expired.

        A successful (hit) GET moves the node to HEAD (most recently used).
        An expired entry is evicted on read and counted as a miss.
        """
        with self._lock:
            node = self._map.get(key)
            if node is None:
                self._misses += 1
                return None

            if self._is_expired(node):
                self._remove_key(key)
                self._misses += 1
                return None

            self._move_to_head(node)
            self._hits += 1
            return node.value

    def delete(self, key: str) -> bool:
        """Delete `key` if present. Returns True if it existed."""
        with self._lock:
            if key not in self._map:
                return False
            self._remove_key(key)
            return True

    def stats(self) -> dict:
        """Return current cache statistics."""
        with self._lock:
            total = self._hits + self._misses
            hit_rate = (self._hits / total) if total > 0 else 0.0
            return {
                "size": len(self._map),
                "capacity": self.capacity,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(hit_rate, 3),
            }

    def __len__(self) -> int:
        with self._lock:
            return len(self._map)

    # ------------------------------------------------------------------
    # Background cleanup worker lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the background TTL cleanup thread (idempotent)."""
        if self._cleanup_thread is not None and self._cleanup_thread.is_alive():
            return
        self._stop_event.clear()
        self._cleanup_thread = threading.Thread(
            target=self._cleanup_loop, daemon=True, name="minicache-cleanup"
        )
        self._cleanup_thread.start()

    def stop(self) -> None:
        """Signal the cleanup thread to stop and wait for it to exit."""
        self._stop_event.set()
        if self._cleanup_thread is not None:
            self._cleanup_thread.join(timeout=self.cleanup_interval + 1)
            self._cleanup_thread = None

    def _cleanup_loop(self) -> None:
        # Event.wait() blocks efficiently (no busy polling) and returns
        # early as soon as stop() sets the event, which is what makes
        # shutdown clean/prompt instead of waiting for the full interval.
        while not self._stop_event.wait(self.cleanup_interval):
            self._remove_expired()

    def _remove_expired(self) -> None:
        """Periodic O(N) scan that removes all expired entries.

        Intentionally simple: this is a full scan every cleanup_interval,
        not a min-heap or timing-wheel. See README for the trade-off.
        """
        with self._lock:
            now = time.monotonic()
            expired_keys = [
                key
                for key, node in self._map.items()
                if node.expire_at is not None and node.expire_at <= now
            ]
            for key in expired_keys:
                self._remove_key(key)

    # ------------------------------------------------------------------
    # Internal linked-list helpers (all callers must hold self._lock)
    # ------------------------------------------------------------------

    def _is_expired(self, node: Node) -> bool:
        return node.expire_at is not None and node.expire_at <= time.monotonic()

    def _insert_at_head(self, node: Node) -> None:
        first = self._head.next
        node.prev = self._head
        node.next = first
        self._head.next = node
        first.prev = node

    def _remove_node(self, node: Node) -> None:
        prev_node, next_node = node.prev, node.next
        prev_node.next = next_node
        next_node.prev = prev_node
        node.prev = None
        node.next = None

    def _move_to_head(self, node: Node) -> None:
        self._remove_node(node)
        self._insert_at_head(node)

    def _remove_key(self, key: str) -> None:
        """Remove a key from both the HashMap and the linked list."""
        node = self._map.pop(key)
        self._remove_node(node)

    def _evict_lru(self) -> None:
        """Evict the least-recently-used node (the one right before TAIL)."""
        lru_node = self._tail.prev
        if lru_node is self._head:
            return  # list is empty, nothing to evict
        self._remove_key(lru_node.key)
