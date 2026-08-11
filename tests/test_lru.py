"""LRU-specific behavior tests: recency, eviction, pointer integrity."""

from app.cache.engine import MiniCache


def test_get_updates_recency():
    cache = MiniCache(capacity=3)
    cache.set("A", 1)
    cache.set("B", 2)
    cache.set("C", 3)

    cache.get("A")  # A is now most recently used
    cache.set("D", 4)  # capacity exceeded -> evicts LRU

    # B should be evicted (it was least recently used), A survives
    assert cache.get("B") is None
    assert cache.get("A") == 1
    assert cache.get("C") == 3
    assert cache.get("D") == 4


def test_capacity_eviction_matches_spec_example():
    """SET A, SET B, SET C, GET A, SET D -> B is evicted."""
    cache = MiniCache(capacity=3)
    cache.set("A", "a")
    cache.set("B", "b")
    cache.set("C", "c")
    cache.get("A")
    cache.set("D", "d")

    assert cache.get("B") is None
    assert len(cache) == 3


def test_update_existing_key_moves_to_head():
    cache = MiniCache(capacity=2)
    cache.set("A", 1)
    cache.set("B", 2)
    cache.set("A", "updated")  # A moves to head, B is now LRU
    cache.set("C", 3)  # evicts B, not A

    assert cache.get("A") == "updated"
    assert cache.get("B") is None
    assert cache.get("C") == 3


def test_removing_head_node():
    cache = MiniCache(capacity=3)
    cache.set("A", 1)
    cache.set("B", 2)
    cache.get("B")  # B moves to head
    cache.delete("B")
    assert cache.get("B") is None
    assert cache.get("A") == 1
    assert len(cache) == 1


def test_removing_tail_node():
    cache = MiniCache(capacity=3)
    cache.set("A", 1)
    cache.set("B", 2)  # A is tail (LRU)
    cache.delete("A")
    assert cache.get("A") is None
    assert cache.get("B") == 2
    assert len(cache) == 1


def test_removing_only_node():
    cache = MiniCache(capacity=3)
    cache.set("A", 1)
    cache.delete("A")
    assert cache.get("A") is None
    assert len(cache) == 0


def test_hashmap_and_list_size_stay_in_sync():
    cache = MiniCache(capacity=5)
    for i in range(5):
        cache.set(f"k{i}", i)
    cache.set("k5", 5)  # triggers eviction

    list_size = 0
    node = cache._head.next  # noqa: SLF001 -- direct structural check
    while node is not cache._tail:
        list_size += 1
        node = node.next

    assert list_size == len(cache._map) == 5
