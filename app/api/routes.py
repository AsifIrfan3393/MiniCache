"""REST API routes. Thin layer that translates HTTP <-> MiniCache engine calls.

The API layer holds no cache logic itself -- it just validates input via
Pydantic, calls the engine, and shapes the response.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.models.schemas import (
    DeleteResponse,
    GetResponse,
    SetRequest,
    SetResponse,
    StatsResponse,
)

router = APIRouter()


@router.post("/set", response_model=SetResponse)
def set_key(payload: SetRequest, request: Request) -> SetResponse:
    cache = request.app.state.cache
    try:
        cache.set(payload.key, payload.value, ttl_seconds=payload.ttl_seconds)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return SetResponse(key=payload.key, value=payload.value, ttl_seconds=payload.ttl_seconds)


@router.get("/get/{key}", response_model=GetResponse)
def get_key(key: str, request: Request) -> GetResponse:
    cache = request.app.state.cache
    value = cache.get(key)
    if value is None:
        raise HTTPException(status_code=404, detail=f"key '{key}' not found or expired")
    return GetResponse(key=key, value=value)


@router.delete("/delete/{key}", response_model=DeleteResponse)
def delete_key(key: str, request: Request) -> DeleteResponse:
    cache = request.app.state.cache
    deleted = cache.delete(key)
    return DeleteResponse(key=key, deleted=deleted)


@router.get("/stats", response_model=StatsResponse)
def get_stats(request: Request) -> StatsResponse:
    cache = request.app.state.cache
    return StatsResponse(**cache.stats())
