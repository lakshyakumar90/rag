"""Pydantic schemas for projects, briefs, decisions, tasks, and revisions."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    visibility: str = Field(default="private", pattern="^(private|workspace)$")


class ProjectUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: str | None = Field(default=None, pattern="^(active|archived)$")
    visibility: str | None = Field(default=None, pattern="^(private|workspace)$")


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    status: str
    visibility: str
    created_by: uuid.UUID | None
    version: int
    created_at: datetime
    updated_at: datetime


class ProjectMemberRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    role: str = Field(default="editor", pattern="^(lead|editor|viewer)$")


class ProjectMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    created_at: datetime


class ProjectBriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=10000)
    origin: str = Field(default="human", pattern="^(human|machine_suggestion)$")
    evidence_refs: list[dict] | None = None
    approve: bool = False


class ProjectBriefResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    version: int
    summary: str
    status: str
    origin: str
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    evidence_refs: list | None
    created_at: datetime


class ProjectDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(pattern="^(decision|constraint|open_question)$")
    title: str = Field(min_length=1, max_length=240)
    content: str = Field(min_length=1, max_length=5000)
    origin: str = Field(default="human", pattern="^(human|machine_suggestion)$")
    evidence_refs: list[dict] | None = None
    approve: bool = False


class ProjectDecisionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=240)
    content: str | None = Field(default=None, min_length=1, max_length=5000)
    status: str | None = Field(
        default=None, pattern="^(proposed|approved|superseded|resolved|rejected)$"
    )
    evidence_refs: list[dict] | None = None


class ProjectDecisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    kind: str
    title: str
    content: str
    status: str
    origin: str
    version: int
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    evidence_refs: list | None
    created_at: datetime
    updated_at: datetime


class ProjectTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=4000)
    owner_user_id: uuid.UUID | None = None
    due_date: datetime | None = None
    origin: str = Field(default="human", pattern="^(human|machine_suggestion)$")
    evidence_refs: list[dict] | None = None


class ProjectTaskUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=4000)
    state: str | None = Field(
        default=None, pattern="^(open|in_progress|blocked|done|cancelled)$"
    )
    owner_user_id: uuid.UUID | None = None
    due_date: datetime | None = None
    approve: bool = False


class ProjectTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str | None
    state: str
    owner_user_id: uuid.UUID | None
    due_date: datetime | None
    origin: str
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    version: int
    evidence_refs: list | None
    created_at: datetime
    updated_at: datetime


class ProjectOverviewResponse(BaseModel):
    project: ProjectResponse
    approved_brief: ProjectBriefResponse | None
    draft_brief: ProjectBriefResponse | None
    decisions: list[ProjectDecisionResponse]
    tasks: list[ProjectTaskResponse]
    visible_document_count: int
    conversation_count: int


class ProjectRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    version: int
    action: str
    actor_user_id: uuid.UUID | None
    origin: str
    snapshot: dict
    created_at: datetime
