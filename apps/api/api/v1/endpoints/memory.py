"""REST endpoints for scoped cognitive memories, evidence, revisions, and lifecycle."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.dependencies import MemberContext, get_embedding_provider
from core.database import get_session
from providers.embeddings import EmbeddingProvider
from schemas.memory import (
    MemoryApproveRequest,
    MemoryCreate,
    MemoryEvidenceResponse,
    MemoryResponse,
    MemoryRevisionResponse,
    MemoryScope,
    MemoryStatus,
    MemoryTier,
    MemoryUpdate,
)
from services.memory import MemoryService

router = APIRouter(prefix="/workspaces/{workspace_id}/memories", tags=["memory"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
EmbeddingsDep = Annotated[EmbeddingProvider, Depends(get_embedding_provider)]


@router.get("", response_model=list[MemoryResponse])
async def list_memories(
    context: MemberContext,
    session: SessionDep,
    tier: Annotated[MemoryTier | None, Query()] = None,
    scope: Annotated[MemoryScope | None, Query()] = None,
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    mem_status: Annotated[MemoryStatus | None, Query(alias="status")] = None,
    include_superseded: Annotated[bool, Query()] = False,
) -> list[MemoryResponse]:
    service = MemoryService(session)
    items = await service.list_memories(
        context.workspace.id,
        tier=tier,
        scope=scope,
        project_id=project_id,
        user_id=context.user.id,
        status=mem_status,
        include_superseded=include_superseded,
    )
    return [MemoryResponse.model_validate(item) for item in items]


@router.post("", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreate,
    context: MemberContext,
    session: SessionDep,
    embeddings: EmbeddingsDep,
) -> MemoryResponse:
    service = MemoryService(session)
    vector: list[float] | None = None
    try:
        vector = await embeddings.embed_query(payload.content)
    except Exception:
        vector = None
    if payload.tier == "procedural":
        mem = await service.create_memory(
            context.workspace.id,
            context.user.id,
            payload.tier,
            payload.content,
            scope=payload.scope,
            project_id=payload.project_id,
            session_id=payload.session_id,
            memory_type=payload.memory_type,
            confidence=payload.confidence,
            importance=payload.importance,
            expires_at=payload.expires_at,
            valid_from=payload.valid_from,
            valid_to=payload.valid_to,
            embedding=vector,
        )
    else:
        _, mem = await service.reconcile_candidate(
            context.workspace.id,
            context.user.id,
            payload.content,
            tier=payload.tier,
            scope=payload.scope,
            project_id=payload.project_id,
            session_id=payload.session_id,
            memory_type=payload.memory_type,
            importance=payload.importance,
            expires_at=payload.expires_at,
            valid_from=payload.valid_from,
            valid_to=payload.valid_to,
            embedding=vector,
        )
        if mem is None:
            existing = await service.list_memories(
                context.workspace.id,
                tier=payload.tier,
                scope=payload.scope,
                project_id=payload.project_id,
                user_id=context.user.id,
                include_superseded=False,
            )
            if existing:
                mem = existing[0]
            else:
                mem = await service.create_memory(
                    context.workspace.id,
                    context.user.id,
                    payload.tier,
                    payload.content,
                    scope=payload.scope,
                    project_id=payload.project_id,
                    session_id=payload.session_id,
                    memory_type=payload.memory_type,
                    confidence=payload.confidence,
                    importance=payload.importance,
                    expires_at=payload.expires_at,
                    valid_from=payload.valid_from,
                    valid_to=payload.valid_to,
                    embedding=vector,
                )
    return MemoryResponse.model_validate(mem)


@router.patch("/{memory_id}", response_model=MemoryResponse)
async def update_memory(
    memory_id: uuid.UUID,
    payload: MemoryUpdate,
    context: MemberContext,
    session: SessionDep,
) -> MemoryResponse:
    service = MemoryService(session)
    updated = await service.update_memory(
        context.workspace.id,
        memory_id,
        content=payload.content,
        status=payload.status,
        confidence=payload.confidence,
        scope=payload.scope,
        actor_user_id=context.user.id,
        reason=payload.reason,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return MemoryResponse.model_validate(updated)


@router.post("/{memory_id}/approve", response_model=MemoryResponse)
async def approve_memory(
    memory_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
    payload: MemoryApproveRequest | None = None,
) -> MemoryResponse:
    service = MemoryService(session)
    updated = await service.approve_candidate(
        context.workspace.id,
        memory_id,
        context.user.id,
        scope=payload.scope if payload else None,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return MemoryResponse.model_validate(updated)


@router.post("/{memory_id}/forget", status_code=status.HTTP_204_NO_CONTENT)
async def forget_memory(
    memory_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
) -> None:
    service = MemoryService(session)
    forgotten = await service.forget_memory(
        context.workspace.id, memory_id, actor_user_id=context.user.id
    )
    if not forgotten:
        raise HTTPException(status_code=404, detail="Memory not found")


@router.get("/{memory_id}/evidence", response_model=list[MemoryEvidenceResponse])
async def list_memory_evidence(
    memory_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
) -> list[MemoryEvidenceResponse]:
    rows = await MemoryService(session).list_evidence(
        context.workspace.id, memory_id
    )
    return [MemoryEvidenceResponse.model_validate(r) for r in rows]


@router.get("/{memory_id}/revisions", response_model=list[MemoryRevisionResponse])
async def list_memory_revisions(
    memory_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
) -> list[MemoryRevisionResponse]:
    rows = await MemoryService(session).list_revisions(
        context.workspace.id, memory_id
    )
    return [MemoryRevisionResponse.model_validate(r) for r in rows]


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: uuid.UUID,
    context: MemberContext,
    session: SessionDep,
) -> None:
    service = MemoryService(session)
    deleted = await service.delete_memory(context.workspace.id, memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")
