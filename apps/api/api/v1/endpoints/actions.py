"""Controlled action approval/execution and opt-in scheduled update endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.dependencies import MemberContext
from core.database import get_session
from services.actions import ActionService

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["actions"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


class ActionDraftCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: str = Field(pattern="^create_project_ticket$")
    payload: dict
    idempotency_key: str = Field(min_length=1, max_length=160)
    project_id: uuid.UUID | None = None


class ActionApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_in_seconds: int = Field(default=3600, ge=60, le=86400)


class ActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    action_type: str
    payload_hash: str
    payload_version: int
    state: str
    irreversible: bool
    external_id: str | None


class ScheduleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    schedule_expr: str = Field(default="0 9 * * 1", max_length=64)
    timezone: str = Field(default="UTC", max_length=64)
    recipient_user_ids: list[uuid.UUID] = Field(default_factory=list)


@router.post(
    "/actions",
    response_model=ActionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_action_draft(
    payload: ActionDraftCreateRequest,
    context: MemberContext,
    session: SessionDep,
) -> ActionResponse:
    req = await ActionService(session).create_draft(
        context,
        action_type=payload.action_type,
        payload=payload.payload,
        idempotency_key=payload.idempotency_key,
        project_id=payload.project_id,
    )
    return ActionResponse.model_validate(req)


@router.post("/actions/{action_id}/approve", response_model=ActionResponse)
async def approve_action(
    action_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
    payload: ActionApproveRequest | None = None,
) -> ActionResponse:
    req = await ActionService(session).approve(
        context,
        action_id,
        expires_in_seconds=payload.expires_in_seconds if payload else 3600,
    )
    return ActionResponse.model_validate(req)


@router.post("/actions/{action_id}/execute", response_model=ActionResponse)
async def execute_action(
    action_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
    dry_run: bool = False,
) -> ActionResponse:
    req = await ActionService(session).execute(
        context, action_id, dry_run=dry_run
    )
    return ActionResponse.model_validate(req)


@router.put("/projects/{project_id}/schedule")
async def upsert_project_schedule(
    project_id: uuid.UUID,
    payload: ScheduleUpdateRequest,
    context: MemberContext,
    session: SessionDep,
) -> dict:
    sched = await ActionService(session).upsert_schedule(
        context,
        project_id,
        enabled=payload.enabled,
        schedule_expr=payload.schedule_expr,
        timezone=payload.timezone,
        recipient_user_ids=payload.recipient_user_ids,
    )
    return {
        "id": str(sched.id),
        "project_id": str(sched.project_id),
        "enabled": sched.enabled,
        "timezone": sched.timezone,
    }
