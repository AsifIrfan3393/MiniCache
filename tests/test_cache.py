"""Basic set/get/delete unit tests, plus one concurrency test."""

import random
import threading

import pytest

from app.cache.engine import MiniCache


def test_set_and_get():
    cache = MiniCache(capacity=3)
    cache.set("a", "1")
    assert cache.get("a") == "1"


def test_get_missing_key_returns_none():
    cache = MiniCache(capacity=3)
    assert cache.get("missing") is None


def test_delete_existing_key():
    cache = MiniCache(capacity=3)
    cache.set("a", "1")
    assert cache.delete("a") is True
    assert cache.get("a") is None


def test_delete_missing_key_returns_false():
    cache = MiniCache(capacity=3)
    assert cache.delete("nope") is False


def test_update_existing_key_overwrites_value():
    cache = MiniCache(capacity=3)
    cache.set("a", "1")
    cache.set("a", "2")
    assert cache.get("a") == "2"
    assert len(cache) == 1


def test_empty_key_raises():
    cache = MiniCache(capacity=3)
    with pytest.raises(ValueError):
        cache.set("", "value")


def test_negative_capacity_raises():
    with pytest.raises(ValueError):
        MiniCache(capacity=0)
    with pytest.raises(ValueError):
        MiniCache(capacity=-1)


def test_negative_ttl_raises():
    cache = MiniCache(capacity=3)
    with pytest.raises(ValueError):
        cache.set("a", "1", ttl_seconds=-5)


def test_len_reflects_size():
    cache = MiniCache(capacity=3)
    cache.set("a", "1")
    cache.set("b", "2")
    assert len(cache) == 2


def test_concurrent_operations_do_not_corrupt_state():
    """Fire ~15 threads doing overlapping SET/GET/DELETE on shared keys.

    This does not assert any specific final contents (that's inherently
    racy/nondeterministic). It asserts internal consistency: the cache
    never exceeds capacity, and the HashMap and linked list never drift
    out of sync with each other.
    """
    capacity = 10
    cache = MiniCache(capacity=capacity)
    keys = [f"key{i}" for i in range(20)]
    num_threads = 15
    ops_per_thread = 200

    def worker():
        for _ in range(ops_per_thread):
            key = random.choice(keys)
            op = random.choice(["set", "get", "delete"])
            if op == "set":
                cache.set(key, random.randint(0, 1000))
            elif op == "get":
                cache.get(key)
            else:
                cache.delete(key)

    threads = [threading.Thread(target=worker) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(cache) <= capacity

    # HashMap size must match linked-list size (no drift/corruption)
    list_size = 0
    node = cache._head.next  # noqa: SLF001 -- direct structural check
    while node is not cache._tail:
        list_size += 1
        node = node.next

    assert list_size == len(cache._map) == len(cache)
