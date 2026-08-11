# MiniCache

A thread-safe, single-process in-memory key-value cache built from scratch using a HashMap and Doubly Linked List for O(1) average LRU operations, with TTL-based expiration, background cleanup, and a FastAPI REST interface.

**Live Demo:** https://minicache.onrender.com/docs

## 1. Project Overview

MiniCache is a small systems-focused project: it implements the core data structure behind real caches (Redis, Memcached, in-process LRU caches) without leaning on any library that does the work for you. No `OrderedDict`, no `functools.lru_cache`, no third-party cache packages — just a HashMap, a doubly linked list, a lock, and a background thread, wired together by hand.

It intentionally stays small enough to fully explain in an interview: every class, every lock, every trade-off.

## 2. Features

- O(1) average `GET` / `SET` / `DELETE`
- LRU eviction when capacity is exceeded
- Per-key TTL (time-to-live) expiration
- Background thread that periodically sweeps expired entries
- Thread-safe via a single `RLock`
- REST API (FastAPI) on top of a cache engine that works standalone
- Hit/miss statistics
- Unit tests, API tests, and a basic concurrency test

## 3. Architecture

```text
                    Client
                      |
                      v
                FastAPI API Layer
                      |
                      v
                 Cache Engine
                 /          \
                /            \
               v              v
          HashMap         Doubly Linked List
               \              /
                \            /
                 v          v
                  Cache Entries (Node)
                       |
                       v
                  TTL Metadata
                       |
                       v
              Background Cleanup Thread
```

The cache engine (`app/cache/engine.py`) has **no dependency on FastAPI**. It can be imported and used on its own:

```python
from app.cache.engine import MiniCache

cache = MiniCache(capacity=3)
cache.set("a", "hello")
cache.get("a")
cache.delete("a")
```

The API layer (`app/api/routes.py`) is a thin translation layer: it validates HTTP input with Pydantic, calls the engine, and shapes the HTTP response. It contains no cache logic itself.

## 4. Data Structures

- **HashMap** (`dict[str, Node]`): maps a key directly to its `Node`, giving O(1) average lookup.
- **Doubly Linked List** (`Node.prev` / `Node.next`): maintains recency order.

  ```text
  HEAD <-> MRU ... LRU <-> TAIL
  ```

  `HEAD` and `TAIL` are sentinel nodes (they hold no real key/value). This removes every "is the list empty / is this the first node" special case from the insert/remove logic — a real node is always strictly between two other nodes.

- **Node** (`app/cache/node.py`): a single class that acts as both the linked-list node *and* the cache entry — it holds `key`, `value`, `expire_at`, `prev`, `next`. A separate `CacheEntry` class was considered but skipped: it would just wrap the same four fields with no added clarity, which conflicts with this project's "no unnecessary abstractions" goal.

## 5. LRU Algorithm

**GET**
```text
HashMap lookup -> find Node -> remove Node from current position
-> move Node to HEAD -> return value
```

**SET (new key)**
```text
create Node -> insert into HashMap -> insert at HEAD
-> if size > capacity: evict TAIL.prev (the LRU node)
```

**SET (existing key)**
```text
update value -> update expiration -> move Node to HEAD
```

**Eviction**
```text
TAIL.prev is the least-recently-used node
-> unlink it from the list -> delete its key from the HashMap
```

Every operation reaches its node through a **single dict lookup**, then does a **constant number of pointer rewires**. There is never a scan of the list — that's what makes this O(1) instead of O(N).

## 6. TTL Design

Each `Node` stores an `expire_at` timestamp (`time.monotonic()`-based, so it's immune to system clock changes/NTP adjustments). `None` means "never expires".

Expiration is checked in two places:

1. **Lazily, on read** — `GET` checks `expire_at` before returning a value. An expired key is removed immediately and counted as a miss.
2. **Actively, via a background thread** — a `threading.Thread` wakes up every `cleanup_interval` seconds (default 1s), scans all entries, and removes any that have expired, even if nobody ever reads them.

**Current implementation:**
```text
Periodic expiration scan -> O(N) per cleanup cycle
```

**Possible production improvement:**
```text
Min-heap (ordered by expire_at) or a timing wheel, so expired
entries can be found and removed without scanning the whole cache.
```

This project intentionally uses the simple O(N) scan. For a small/medium cache size, a full scan once a second is cheap and easy to reason about — the min-heap/timing-wheel approach adds real complexity (a second data structure to keep in sync with the HashMap+list) for a win that only matters at large scale. This is a deliberate medium-level trade-off, not an oversight.

## 7. Concurrency Model

A single `threading.RLock` protects every read/write of shared state (the HashMap and the linked list).

- **Thread**: the background TTL-cleanup worker runs on its own `threading.Thread`, independent of request-handling threads/coroutines.
- **Mutual exclusion**: the `RLock` ensures only one thread can mutate the HashMap/list at a time.
- **Critical section**: any block of code touching `_map`, `_head`, `_tail`, or a `Node`'s `prev`/`next` pointers — every such block acquires the lock first.
- **Why `RLock` and not `Lock`**: some engine methods call other lock-acquiring internal methods while already holding the lock (e.g. `get()` calls `_remove_key()` on an expired entry while still inside `with self._lock:`). A plain `Lock` would deadlock the same thread trying to re-acquire it; `RLock` allows re-entry by the thread that already holds it.
- **Race condition (if unprotected)**: two threads could both read `tail.prev`, both decide to evict the "same" LRU node, and one of the resulting `del self._map[key]` calls would `KeyError` on an already-removed key — or worse, pointers could be rewired inconsistently, corrupting the list (e.g. a node pointing to a `next` that no longer points back to it).
- **Lock contention**: because there is exactly one lock for the whole cache, every operation — even independent operations on unrelated keys — serializes through it. Under high concurrency this becomes a bottleneck: threads spend time waiting instead of doing work. (Section 12 discusses sharding as the standard fix for this.)

## 8. API Endpoints

| Method | Path           | Description                          |
| ------ | -------------- | ------------------------------------ |
| POST   | `/set`         | Insert or update a key                |
| GET    | `/get/{key}`   | Retrieve a value (updates LRU order) |
| DELETE | `/delete/{key}`| Remove a key                          |
| GET    | `/stats`       | Return hit/miss/size statistics       |

### POST /set
```json
{ "key": "user:123", "value": "Asif", "ttl_seconds": 30 }
```

### GET /get/{key}
```json
{ "key": "user:123", "value": "Asif" }
```
Missing or expired -> `404` with a JSON error message.

### DELETE /delete/{key}
```json
{ "key": "user:123", "deleted": true }
```

### GET /stats
```json
{ "size": 3, "capacity": 100, "hits": 150, "misses": 23, "hit_rate": 0.867 }
```

**Statistics convention**: an existing, unexpired `GET` is a *hit*. A missing key **or** an expired key is a *miss*.

## 9. Complexity Analysis

| Operation      | Complexity   | Why                                                                 |
| -------------- | ------------ | -------------------------------------------------------------------- |
| GET            | O(1) average | Dict lookup + constant pointer rewires to move node to HEAD          |
| SET            | O(1) average | Dict lookup/insert + constant pointer rewires                        |
| DELETE         | O(1) average | Dict lookup + constant pointer unlink                                 |
| Move to MRU    | O(1)         | Unlink node, relink at HEAD — fixed number of pointer updates        |
| LRU eviction   | O(1)         | TAIL.prev is always a direct pointer to the node to evict            |
| TTL cleanup scan | O(N)       | Must inspect every entry once per cleanup cycle to find expired ones |

## 10. Setup & Running

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**Run the API:**
```bash
uvicorn app.main:app --reload
```

**Run the standalone smoke test (no server needed):**
```bash
python run.py
```

## 11. Testing

```bash
python -m pytest
```

Test files:
- `tests/test_cache.py` — basic set/get/delete + one concurrency test
- `tests/test_lru.py` — recency, eviction, pointer integrity
- `tests/test_ttl.py` — expiration, background cleanup
- `tests/test_api.py` — all four endpoints, missing/expired keys, invalid input

### curl examples

```bash
curl -X POST localhost:8000/set -H "Content-Type: application/json" \
  -d '{"key": "user:123", "value": "Asif", "ttl_seconds": 30}'

curl localhost:8000/get/user:123

curl -X DELETE localhost:8000/delete/user:123

curl localhost:8000/stats
```

## 12. System Design / Scaling (conceptual only — not implemented)

MiniCache is a single-node, single-process cache. Here's how it could conceptually evolve — none of this is implemented in code, by design.

**Sharding**: split keys across N independent `MiniCache` instances using `hash(key) % N`. Each shard gets its own HashMap, linked list, and lock. Since each shard's lock only protects that shard's data, unrelated keys on different shards no longer contend for the same lock — this directly addresses the single-lock bottleneck described in Section 7.

**Consistent hashing**: instead of `hash(key) % N` (which reshuffles almost every key when N changes), map both nodes and keys onto a hash ring. Adding/removing a node only remaps the keys between it and its neighbor on the ring, minimizing cache churn during scaling events.

**Replication**: each shard could have one or more replica nodes holding a copy of its data. If the primary fails, a replica can take over, improving availability at the cost of extra memory and keeping replicas in sync.

```text
Client
  |
  v
MiniCache (single node)
  |
  +-- HashMap
  +-- LRU list
  +-- TTL
  +-- Lock
```
becomes, conceptually:
```text
Client -> hash(key) -> Shard 1 / Shard 2 / ... / Shard N
                          (each with its own HashMap + LRU + Lock,
                           optionally with a replica for failover)
```

## 13. Limitations

MiniCache intentionally does **not** provide:

- Persistence (data is lost on restart)
- Replication or distributed clustering
- Authentication / encryption
- The Redis wire protocol
- Multi-node coordination
- Advanced expiration structures (min-heap, timing wheel)
- Pub/sub, transactions, or a metrics/monitoring server

These are out of scope on purpose — the goal is a small, fully-explainable project that demonstrates the underlying concepts, not a Redis competitor.

One implementation detail worth knowing: since `None` is used to represent both "missing key" and "the stored value happens to be `None`" in `MiniCache.get()`, storing an actual `None` value is indistinguishable from a miss at the engine level. This is a reasonable simplification for this project's scope, but a production cache would use a sentinel object instead of `None` to disambiguate.

## 14. Importanat Design Decisions

### DSA

1. **Why HashMap + Doubly Linked List?** The HashMap gives O(1) lookup by key; the DLL gives O(1) reordering and O(1) removal from any position (you have a direct pointer, so no scan is needed). Together they give O(1) LRU operations.
2. **Why doubly, not singly, linked?** To remove a node in O(1) you need to update its neighbors' pointers. A singly linked list only knows `next`, so removing a node requires scanning from the head to find its predecessor — O(N). A doubly linked list has `prev` directly.
3. **Why LRU over other policies?** LRU approximates "keep what's likely to be reused soon" using only recency, is cheap to implement, and is the industry-standard default (used by Redis, CPU caches, OS page replacement).
4. **Why not FIFO?** FIFO evicts by insertion order regardless of usage — it can evict a frequently-used hot key just because it was inserted first. LRU is usually a better fit for real access patterns.
5. **GET complexity?** O(1) average — one dict lookup, then constant-time pointer rewiring to move the node to HEAD.
6. **SET complexity?** O(1) average — dict lookup/insert plus constant-time linked-list insert (and possibly one O(1) eviction).
7. **How does eviction work?** When size exceeds capacity after an insert, the node just before TAIL (the LRU node) is unlinked and its key removed from the HashMap — both O(1).

### OS / Concurrency

8. **What is a thread?** An independent unit of execution within a process, sharing the process's memory space with other threads.
9. **What is a race condition?** When multiple threads access shared state concurrently and the outcome depends on the (unpredictable) order of execution — e.g. two threads both reading and then both writing based on stale data.
10. **What is a critical section?** A block of code that accesses shared state and must not be executed by more than one thread at the same time.
11. **Why RLock instead of Lock?** Some internal methods call other lock-acquiring methods while already holding the lock (e.g. `get()` removing an expired entry). `RLock` lets the *same* thread re-acquire a lock it already holds; a plain `Lock` would deadlock in that case.
12. **What happens without locking?** Two threads could interleave list pointer updates and corrupt the structure — e.g. a node's `next` pointing to a node whose `prev` no longer points back, or a key evicted twice, causing a `KeyError` or silently losing another entry.
13. **What is lock contention?** When multiple threads frequently block waiting for the same lock, reducing effective parallelism — throughput drops because threads spend time waiting instead of working.
14. **How could contention be reduced?** Shard the cache into N independent instances, each with its own lock, so unrelated keys don't contend for the same lock (see Section 12).

### TTL

15. **Why TTL?** To let entries automatically expire — useful for caching data that becomes stale after a known period (sessions, rate limits, temporary tokens).
16. **How does expiration work here?** Each entry stores an absolute expiration timestamp. It's checked lazily on `GET`, and actively by a background thread that scans and removes expired entries periodically.
17. **Why a background thread instead of only lazy checks?** Lazy-only expiration means an expired key that's never read again stays in memory forever, wasting space (and could prevent otherwise-valid capacity-based evictions of other keys from happening at the "right" time). A background sweep bounds how long expired data can linger.
18. **Complexity of the current cleanup strategy?** O(N) per cleanup cycle — it inspects every entry to find expired ones.
19. **How could expiration be optimized?** A min-heap ordered by expiration time (pop only truly-expired entries in O(log N)) or a timing wheel, so cleanup doesn't need to touch non-expired entries.

### System Design

20. **How would you scale MiniCache?** Shard by `hash(key)` across multiple instances, each with its own lock/HashMap/list, to reduce contention and let it hold more data than one machine's memory. See Section 12.

## Project Explanation

MiniCache is an in-memory key-value cache I built from scratch to demonstrate core data structures, OS concepts, and system design — without relying on any library that implements caching for me. The core is a HashMap combined with a doubly linked list: the HashMap gives O(1) key lookup, and the linked list — ordered from most- to least-recently-used — lets me move a node to the front or evict the tail in O(1), because I always have a direct pointer to the node I need, never a scan. Each entry also carries an optional TTL; expired entries are removed lazily on read and actively by a background thread that sweeps the cache once a second using `threading.Event` for efficient, non-busy sleeping. A single `RLock` protects all the shared state, and I can explain exactly what would go wrong without it — corrupted pointers, double-eviction — and why a single global lock becomes a bottleneck at scale, and how sharding by key hash would fix that. On top, I built a small FastAPI REST layer exposing set/get/delete/stats, fully separated from the engine so the cache logic is testable and understandable on its own. I wrote unit tests for LRU correctness, TTL expiration, and a concurrency test with ~15 threads confirming the HashMap and linked list never drift out of sync.
