"""Pydantic request/response schemas for the MiniCache REST API."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class SetRequest(BaseModel):
    key: str = Field(..., description="Cache key")
    value: Any = Field(..., description="Value to store")
    ttl_seconds: Optional[float] = Field(
        default=None, description="Seconds until expiration. None = no expiration."
    )

    @field_validator("key")
    @classmethod
    def key_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("key cannot be empty")
        return v

    @field_validator("ttl_seconds")
    @classmethod
    def ttl_must_not_be_negative(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and v < 0:
            raise ValueError("ttl_seconds cannot be negative")
        return v


class SetResponse(BaseModel):
    key: str
    value: Any
    ttl_seconds: Optional[float] = None


class GetResponse(BaseModel):
    key: str
    value: Any


class DeleteResponse(BaseModel):
    key: str
    deleted: bool


class StatsResponse(BaseModel):
    size: int
    capacity: int
    hits: int
    misses: int
    hit_rate: float


class ErrorResponse(BaseModel):
    detail: str
