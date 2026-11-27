"""Evaluation engine request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EvalDatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)


class EvalDatasetResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    case_count: int = 0
    created_at: datetime


class EvalCaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)
    expected_answer: str | None = None
    expected_document_ids: list[str] | None = None
    expected_chunk_ids: list[str] | None = None
    expected_keywords: list[str] | None = None
    source_message_id: uuid.UUID | None = None
    slice_name: str | None = Field(default=None, max_length=64)
    suite_type: str = Field(default="qa", max_length=32)
    expected_abstention: bool | None = None
    project_id: uuid.UUID | None = None
    persona_user_id: uuid.UUID | None = None


class EvalCaseResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    workspace_id: uuid.UUID
    question: str
    expected_answer: str | None
    expected_document_ids: list[str] | None
    expected_chunk_ids: list[str] | None
    expected_keywords: list[str] | None
    source_message_id: uuid.UUID | None
    created_at: datetime


class EvalRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    top_k: int = Field(default=5, ge=1, le=50)
    run_async: bool = False
    repetitions: int = Field(default=1, ge=1, le=5)


class EvalResultResponse(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    case_id: uuid.UUID
    question: str
    generated_answer: str | None
    retrieved_document_ids: list[str] | None
    retrieved_chunk_ids: list[str] | None
    recall_at_k: float | None
    mrr: float | None
    ndcg_at_k: float | None
    faithfulness: float | None
    answer_relevancy: float | None
    citation_accuracy: float | None
    judge_reasoning: dict | None
    passed: bool
    latency_ms: float | None


class EvalRunResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    workspace_id: uuid.UUID
    status: str
    top_k: int
    total_cases: int
    completed_cases: int
    recall_at_k: float | None
    mrr: float | None
    ndcg_at_k: float | None
    faithfulness: float | None
    answer_relevancy: float | None
    citation_accuracy: float | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class EvalRunDetailResponse(EvalRunResponse):
    results: list[EvalResultResponse] = Field(default_factory=list)
    failures: list[EvalResultResponse] = Field(default_factory=list)


class OnlineEvalPolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    sample_rate: float = Field(default=0.1, ge=0.0, le=1.0)
    idle_seconds: int = Field(default=300, ge=0, le=86400)
    daily_budget_usd: float = Field(default=1.0, ge=0.0, le=1000.0)


class OnlineEvalPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    workspace_id: uuid.UUID
    enabled: bool
    sample_rate: float
    idle_seconds: int
    daily_budget_usd: float


class OnlineSampleAnnotateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    human_label: str = Field(pattern="^(pass|fail|needs_review)$")
    human_score: float = Field(ge=0.0, le=1.0)


class OnlineSampleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    execution_run_id: uuid.UUID | None
    redacted_summary: dict
    judge_score: float | None
    judge_version: str | None
    human_label: str | None
    human_score: float | None
    promoted_case_id: uuid.UUID | None
    created_at: datetime
