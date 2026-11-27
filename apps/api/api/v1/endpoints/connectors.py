"""Endpoints for connectors, document versions, knowledge-gap inbox, and restore."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.dependencies import AdminContext, MemberContext
from core.database import get_session
from models.connector import ConnectorConnection, KnowledgeGap
from services.connectors import ConnectorService

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["connectors"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


class ConnectionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connector_type: str = Field(pattern="^(github|google_drive)$")
    name: str = Field(min_length=1, max_length=160)
    token: str = Field(min_length=4, max_length=2048)
    scopes: list[str] = Field(default_factory=list)
    project_id: uuid.UUID | None = None
    freshness_limit_seconds: int = Field(default=86400, ge=60, le=2592000)


class ConnectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    connector_type: str
    name: str
    credential_last4: str | None
    scopes: list[str] | None
    status: str
    freshness_limit_seconds: int


class KnowledgeGapCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(pattern="^(conflict|staleness|missing_evidence)$")
    title: str = Field(min_length=1, max_length=240)
    detail: str = Field(min_length=1, max_length=4000)
    project_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None


class KnowledgeGapResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    document_id: uuid.UUID | None
    kind: str
    title: str
    detail: str
    status: str


@router.get("/connectors", response_model=list[ConnectionResponse])
async def list_connections(
    context: AdminContext, session: SessionDep
) -> list[ConnectionResponse]:
    rows = (
        await session.execute(
            select(ConnectorConnection).where(
                ConnectorConnection.workspace_id == context.workspace.id
            )
        )
    ).scalars().all()
    return [ConnectionResponse.model_validate(r) for r in rows]


@router.post(
    "/connectors",
    response_model=ConnectionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_connection(
    payload: ConnectionCreateRequest,
    context: AdminContext,
    session: SessionDep,
) -> ConnectionResponse:
    conn = await ConnectorService(session).create_connection(
        workspace_id=context.workspace.id,
        connector_type=payload.connector_type,
        name=payload.name,
        token=payload.token,
        scopes=payload.scopes,
        project_id=payload.project_id,
        freshness_limit_seconds=payload.freshness_limit_seconds,
        created_by=context.user.id,
    )
    return ConnectionResponse.model_validate(conn)


@router.post(
    "/connectors/{connection_id}/revoke", response_model=ConnectionResponse
)
async def revoke_connection(
    connection_id: uuid.UUID,
    context: AdminContext,
    session: SessionDep,
) -> ConnectionResponse:
    conn = await ConnectorService(session).revoke_connection(
        context.workspace.id, connection_id
    )
    if conn is None:
        raise HTTPException(status_code=404, detail="Connection not found")
    return ConnectionResponse.model_validate(conn)


@router.get("/knowledge-gaps", response_model=list[KnowledgeGapResponse])
async def list_knowledge_gaps(
    context: MemberContext, session: SessionDep
) -> list[KnowledgeGapResponse]:
    rows = (
        await session.execute(
            select(KnowledgeGap).where(
                KnowledgeGap.workspace_id == context.workspace.id
            )
        )
    ).scalars().all()
    return [KnowledgeGapResponse.model_validate(r) for r in rows]


@router.post(
    "/knowledge-gaps",
    response_model=KnowledgeGapResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_knowledge_gap(
    payload: KnowledgeGapCreateRequest,
    context: MemberContext,
    session: SessionDep,
) -> KnowledgeGapResponse:
    gap = await ConnectorService(session).create_knowledge_gap(
        workspace_id=context.workspace.id,
        kind=payload.kind,
        title=payload.title,
        detail=payload.detail,
        project_id=payload.project_id,
        document_id=payload.document_id,
    )
    return KnowledgeGapResponse.model_validate(gap)


@router.post("/restore-drill")
async def run_restore_drill(
    context: AdminContext, session: SessionDep
) -> dict:
    return await ConnectorService(session).verify_restore_drill(context.workspace.id)
