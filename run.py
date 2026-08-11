"""Standalone smoke test for the MiniCache engine.

Demonstrates LRU + TTL behavior directly against the cache engine --
no web server required. Run with:

    python run.py
"""

from __future__ import annotations

import time

from app.cache.engine import MiniCache


def line(msg: str) -> None:
    print(f"-> {msg}")


def main() -> None:
    print("=== MiniCache smoke test ===\n")

    print("--- LRU behavior (capacity=3) ---")
    cache = MiniCache(capacity=3)

    cache.set("A", "1")
    line("SET A")
    cache.set("B", "2")
    line("SET B")
    cache.set("C", "3")
    line("SET C")
    line(f"List order (MRU->LRU): {order(cache)}")

    line(f"GET A -> {cache.get('A')}  (A becomes most recently used)")
    line(f"List order (MRU->LRU): {order(cache)}")

    cache.set("D", "4")
    line("SET D  (capacity exceeded -> evicts LRU, which is now B, not A)")
    line(f"List order (MRU->LRU): {order(cache)}")

    line(f"GET B -> {cache.get('B')}  (expected: None, B was evicted)")

    print("\n--- TTL behavior ---")
    cache.set("temp", "expires-soon", ttl_seconds=1)
    line("SET temp with ttl_seconds=1")
    line(f"GET temp (immediately) -> {cache.get('temp')}")
    time.sleep(1.2)
    line(f"GET temp (after 1.2s)  -> {cache.get('temp')}  (expected: None, expired)")

    print("\n--- DELETE ---")
    cache.delete("C")
    line("DELETE C")
    line(f"GET C -> {cache.get('C')}  (expected: None)")

    print("\n--- Stats ---")
    line(f"stats() -> {cache.stats()}")

    print("\n=== Smoke test complete ===")


def order(cache: MiniCache) -> list[str]:
    """Walk the linked list from HEAD to TAIL to show current MRU->LRU order."""
    keys = []
    node = cache._head.next  # noqa: SLF001 -- internal access is fine for this demo
    while node is not cache._tail:
        keys.append(node.key)
        node = node.next
    return keys


if __name__ == "__main__":
    main()
