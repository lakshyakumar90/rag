"""Weekly-update workflow and editable artifact endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.dependencies import MemberContext
from core.database import get_session
from services.workflows import WeeklyUpdateWorkflowService

router = APIRouter(
    prefix="/workspaces/{workspace_id}/projects/{project_id}",
    tags=["workflows"],
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


class WeeklyUpdateLaunchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=160)
    memory_enabled: bool = True
    title: str | None = Field(default=None, max_length=240)
    execute_now: bool = True


class ArtifactEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    sections: dict
    feedback_accepted: bool | None = None
    feedback_notes: str | None = Field(default=None, max_length=2000)


class ArtifactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    workflow_run_id: uuid.UUID | None
    artifact_type: str
    title: str
    status: str
    current_version: int


@router.post("/workflows/weekly-update", status_code=201)
async def launch_weekly_update(
    project_id: uuid.UUID,
    payload: WeeklyUpdateLaunchRequest,
    context: MemberContext,
    session: SessionDep,
) -> dict:
    svc = WeeklyUpdateWorkflowService(session)
    run = await svc.launch(
        context,
        project_id,
        idempotency_key=payload.idempotency_key,
        memory_enabled=payload.memory_enabled,
        title=payload.title,
    )
    artifact = None
    if payload.execute_now:
        run, artifact = await svc.execute_run(context, run.id)
    return {
        "workflow_run_id": str(run.id),
        "status": run.status,
        "artifact": (
            ArtifactResponse.model_validate(artifact).model_dump(mode="json")
            if artifact is not None
            else None
        ),
    }


@router.patch("/artifacts/{artifact_id}", response_model=ArtifactResponse)
async def edit_artifact(
    project_id: uuid.UUID,
    artifact_id: uuid.UUID,
    payload: ArtifactEditRequest,
    context: MemberContext,
    session: SessionDep,
) -> ArtifactResponse:
    art, _ = await WeeklyUpdateWorkflowService(session).edit_artifact(
        context,
        project_id,
        artifact_id,
        expected_version=payload.expected_version,
        sections=payload.sections,
        feedback_accepted=payload.feedback_accepted,
        feedback_notes=payload.feedback_notes,
    )
    return ArtifactResponse.model_validate(art)


@router.post("/artifacts/{artifact_id}/approve", response_model=ArtifactResponse)
async def approve_artifact(
    project_id: uuid.UUID,
    artifact_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
) -> ArtifactResponse:
    art = await WeeklyUpdateWorkflowService(session).approve_artifact(
        context, project_id, artifact_id
    )
    return ArtifactResponse.model_validate(art)


@router.get("/artifacts/{artifact_id}/export", response_class=PlainTextResponse)
async def export_artifact_markdown(
    project_id: uuid.UUID,
    artifact_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
) -> str:
    return await WeeklyUpdateWorkflowService(session).export_markdown(
        context, project_id, artifact_id
    )
