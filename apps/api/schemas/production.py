"""Production-feature request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vote: str = Field(pattern="^(up|down)$")
    comment: str | None = Field(default=None, max_length=1000)


class FeedbackResponse(BaseModel):
    message_id: uuid.UUID
    vote: str
    comment: str | None
    created_at: datetime


class UsageResponse(BaseModel):
    workspace_id: uuid.UUID
    queries: int
    answers: int
    input_tokens: int
    output_tokens: int
    estimated_token_answers: int
    documents: int
    storage_bytes: int
    feedback_up: int
    feedback_down: int


class QuestionStat(BaseModel):
    question: str
    count: int


class DocumentStat(BaseModel):
    document_id: uuid.UUID | None
    filename: str
    citations: int


class AnalyticsResponse(BaseModel):
    workspace_id: uuid.UUID
    most_asked: list[QuestionStat]
    low_confidence_count: int
    low_confidence_questions: list[QuestionStat]
    most_cited: list[DocumentStat]


class AuditEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID | None
    actor_email: str
    action: str
    target_type: str | None
    target_id: str | None
    details: dict | None
    created_at: datetime


class UsageLedgerResponse(BaseModel):
    workspace_id: uuid.UUID
    events: int
    input_tokens: int
    output_tokens: int
    measured_events: int
    estimated_events: int
    unknown_events: int
    failed_or_incomplete_events: int
    auxiliary_events: int
    estimated_cost_usd: float
    provider_cost_usd: float
    monthly_limit_usd: float | None = None
    alert_threshold_pct: int | None = None
    alert_triggered: bool = False


class ExecutionSpanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_span_id: uuid.UUID | None
    operation: str
    provider: str | None
    model: str | None
    attempt: int
    status: str
    error_category: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    diagnostics: dict | None


class ExecutionRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    project_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    operation: str
    provider: str | None
    model: str | None
    status: str
    error_category: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None


class ExecutionRunListResponse(BaseModel):
    items: list[ExecutionRunSummary]
    total: int
    limit: int
    offset: int


class ExecutionRunDetailResponse(ExecutionRunSummary):
    cancel_reason: str | None
    diagnostics: dict | None
    spans: list[ExecutionSpanResponse]


class WorkspaceBudgetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monthly_limit_usd: float | None = Field(default=None, ge=0.0)
    alert_threshold_pct: int = Field(default=80, ge=1, le=100)
    hard_stop: bool = False
    retention_days: int = Field(default=90, ge=1, le=3650)


class WorkspaceBudgetResponse(BaseModel):
    workspace_id: uuid.UUID
    monthly_limit_usd: float | None
    alert_threshold_pct: int
    hard_stop: bool
    retention_days: int
    last_alert_at: datetime | None
    current_month_spend_usd: float
    active_reserved_usd: float
