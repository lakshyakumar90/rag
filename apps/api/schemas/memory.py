"""Schemas for first-party scoped memory CRUD, evidence, revisions, and lifecycle."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MemoryTier = Literal["semantic", "episodic", "procedural"]
MemoryScope = Literal["personal", "project", "workspace", "session"]
MemoryStatus = Literal[
    "candidate", "active", "disputed", "superseded", "expired", "retracted"
]


class MemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier: MemoryTier = "semantic"
    scope: MemoryScope = "workspace"
    project_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    memory_type: str = Field(default="fact", max_length=32)
    content: str = Field(min_length=1, max_length=4000)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    expires_at: datetime | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(default=None, min_length=1, max_length=4000)
    status: MemoryStatus | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    scope: MemoryScope | None = None
    reason: str | None = Field(default=None, max_length=400)


class MemoryApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: MemoryScope | None = None


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID | None
    scope: str
    owner_user_id: uuid.UUID | None
    project_id: uuid.UUID | None
    session_id: uuid.UUID | None
    tier: str
    memory_type: str
    content: str
    status: str
    superseded_by_id: uuid.UUID | None
    confidence: float
    confidence_provenance: str
    importance: float
    expires_at: datetime | None
    valid_from: datetime | None
    valid_to: datetime | None
    recorded_at: datetime
    legacy_review_required: bool
    created_at: datetime
    updated_at: datetime


class MemoryEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    memory_id: uuid.UUID
    source_type: str
    source_id: str
    source_version: str | None
    quote: str | None
    reliability: float
    created_at: datetime


class MemoryRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    memory_id: uuid.UUID
    action: str
    actor_user_id: uuid.UUID | None
    reason: str | None
    snapshot: dict
    created_at: datetime
