"""FastAPI application entrypoint.

Uses FastAPI's lifespan context manager to start the background TTL
cleanup thread on startup and stop it cleanly on shutdown, so we never
leave an orphaned background thread running.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.cache.engine import MiniCache

CAPACITY = 100
CLEANUP_INTERVAL_SECONDS = 1.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.cache = MiniCache(capacity=CAPACITY, cleanup_interval=CLEANUP_INTERVAL_SECONDS)
    app.state.cache.start()
    yield
    app.state.cache.stop()


app = FastAPI(title="MiniCache", description="A thread-safe in-memory LRU+TTL cache", lifespan=lifespan)
app.include_router(router)


@app.get("/")
def root():
    return {"service": "MiniCache", "status": "running"}
