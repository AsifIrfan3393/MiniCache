"""TTL expiration and background cleanup tests."""

import time

from app.cache.engine import MiniCache


def test_ttl_expiration():
    cache = MiniCache(capacity=3)
    cache.set("a", "1", ttl_seconds=0.3)
    assert cache.get("a") == "1"
    time.sleep(0.4)
    assert cache.get("a") is None


def test_no_ttl_entry_remains():
    cache = MiniCache(capacity=3)
    cache.set("a", "1")  # no ttl
    time.sleep(0.3)
    assert cache.get("a") == "1"


def test_expired_get_counts_as_miss():
    cache = MiniCache(capacity=3)
    cache.set("a", "1", ttl_seconds=0.2)
    time.sleep(0.3)
    cache.get("a")
    stats = cache.stats()
    assert stats["misses"] >= 1


def test_background_cleanup_removes_expired_entries():
    cache = MiniCache(capacity=3, cleanup_interval=0.2)
    cache.set("a", "1", ttl_seconds=0.2)
    cache.start()
    try:
        time.sleep(0.6)
        # entry should be gone from internal state even without a get()
        assert "a" not in cache._map  # noqa: SLF001 -- verifying cleanup thread worked
        assert len(cache) == 0
    finally:
        cache.stop()


def test_cleanup_thread_starts_and_stops_cleanly():
    cache = MiniCache(capacity=3, cleanup_interval=0.1)
    cache.start()
    assert cache._cleanup_thread is not None  # noqa: SLF001
    assert cache._cleanup_thread.is_alive()  # noqa: SLF001
    cache.stop()
    assert cache._cleanup_thread is None  # noqa: SLF001
