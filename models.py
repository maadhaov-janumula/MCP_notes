"""Pydantic models for request/response payloads."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NoteCreate(BaseModel):
    """Schema for creating a note."""

    title: str = Field(..., min_length=1, max_length=255)
    body: str = Field(..., min_length=1)


class NoteUpdate(BaseModel):
    """Schema for updating a note body."""

    body: str = Field(..., min_length=1)


class NoteOut(BaseModel):
    """Schema returned by note tools."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    created_at: datetime
    updated_at: datetime

