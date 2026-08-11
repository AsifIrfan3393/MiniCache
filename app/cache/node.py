"""Node used by the intrusive doubly linked list inside MiniCache.

Each Node is both the linked-list element AND the cache entry: it stores
the key/value pair, the TTL expiration timestamp, and prev/next pointers.
Keeping this in a single class (rather than a separate Node + CacheEntry
pair) avoids an extra layer of indirection that isn't needed here -- the
HashMap maps key -> Node directly, and the Node maps directly into its
position in the list.
"""

from __future__ import annotations

from typing import Any, Optional


class Node:
    """A single doubly linked list node / cache entry.

    Attributes:
        key: The cache key. `None` for the two sentinel nodes (HEAD/TAIL).
        value: The cached value.
        expire_at: Absolute `time.monotonic()` timestamp after which this
            entry is considered expired. `None` means "never expires".
        prev: Previous node in the list (towards HEAD / most recently used).
        next: Next node in the list (towards TAIL / least recently used).
    """

    __slots__ = ("key", "value", "expire_at", "prev", "next")

    def __init__(
        self,
        key: Optional[str],
        value: Any = None,
        expire_at: Optional[float] = None,
    ) -> None:
        self.key = key
        self.value = value
        self.expire_at = expire_at
        self.prev: Optional["Node"] = None
        self.next: Optional["Node"] = None
