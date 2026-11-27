"""MemoryService: CRUD, evidence, revisions, tombstones, outbox, and lifecycle."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.memory import (
    MemoryEvidence,
    MemoryOutbox,
    MemoryRevision,
    MemoryTombstone,
    WorkspaceMemory,
)
from providers.llm.base import LLMProvider
from services.memory import reconciliation, retrieval
from services.memory.reconciliation import ReconcileDecision
from services.memory.safety import content_hash


class MemoryService:
    """Manages scoped memories, evidence, revisions, outbox, and expiration."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _record_revision(
        self,
        mem: WorkspaceMemory,
        *,
        action: str,
        actor_user_id: uuid.UUID | None = None,
        reason: str | None = None,
    ) -> MemoryRevision:
        rev = MemoryRevision(
            id=uuid.uuid4(),
            memory_id=mem.id,
            workspace_id=mem.workspace_id,
            action=action,
            actor_user_id=actor_user_id,
            reason=reason[:400] if reason else None,
            snapshot={
                "scope": mem.scope,
                "tier": mem.tier,
                "memory_type": mem.memory_type,
                "status": mem.status,
                "content": mem.content,
                "confidence": mem.confidence,
                "importance": mem.importance,
                "valid_from": mem.valid_from.isoformat() if mem.valid_from else None,
                "valid_to": mem.valid_to.isoformat() if mem.valid_to else None,
            },
        )
        self._session.add(rev)
        await self._session.flush()
        return rev

    async def add_evidence(
        self,
        *,
        memory_id: uuid.UUID,
        workspace_id: uuid.UUID,
        source_type: str,
        source_id: str,
        source_version: str | None = None,
        quote: str | None = None,
        reliability: float = 0.8,
    ) -> MemoryEvidence:
        ev = MemoryEvidence(
            id=uuid.uuid4(),
            memory_id=memory_id,
            workspace_id=workspace_id,
            source_type=source_type,
            source_id=source_id,
            source_version=source_version,
            quote=quote[:1000] if quote else None,
            reliability=reliability,
        )
        self._session.add(ev)
        await self._session.flush()
        return ev

    async def list_memories(
        self,
        workspace_id: uuid.UUID,
        *,
        tier: str | None = None,
        scope: str | None = None,
        project_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
        status: str | None = None,
        include_superseded: bool = False,
    ) -> list[WorkspaceMemory]:
        conditions = [WorkspaceMemory.workspace_id == workspace_id]
        if tier:
            conditions.append(WorkspaceMemory.tier == tier)
        if scope:
            conditions.append(WorkspaceMemory.scope == scope)
        if project_id is not None:
            conditions.append(WorkspaceMemory.project_id == project_id)
        if user_id is not None:
            conditions.append(
                or_(
                    WorkspaceMemory.scope != "personal",
                    WorkspaceMemory.owner_user_id == user_id,
                )
            )
        if status:
            conditions.append(WorkspaceMemory.status == status)
        elif not include_superseded:
            conditions.append(WorkspaceMemory.status == "active")
        stmt = (
            select(WorkspaceMemory)
            .where(*conditions)
            .order_by(WorkspaceMemory.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create_memory(
        self,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID | None,
        tier: str,
        content: str,
        *,
        scope: str = "workspace",
        owner_user_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        session_id: uuid.UUID | None = None,
        memory_type: str = "fact",
        status: str = "active",
        confidence: float = 0.9,
        confidence_provenance: str = "explicit",
        importance: float = 0.5,
        expires_at: datetime | None = None,
        valid_from: datetime | None = None,
        valid_to: datetime | None = None,
        subject: str | None = None,
        relation: str | None = None,
        value_text: str | None = None,
        source_key: str | None = None,
        embedding: list[float] | None = None,
    ) -> WorkspaceMemory:
        resolved_owner = owner_user_id or (user_id if scope == "personal" else None)
        mem = WorkspaceMemory(
            workspace_id=workspace_id,
            user_id=user_id,
            scope=scope,
            owner_user_id=resolved_owner,
            project_id=project_id,
            session_id=session_id,
            tier=tier,
            memory_type=memory_type,
            content=content.strip(),
            subject=subject,
            relation=relation,
            value_text=value_text,
            status=status,
            confidence=confidence,
            confidence_provenance=confidence_provenance,
            importance=importance,
            expires_at=expires_at,
            valid_from=valid_from,
            valid_to=valid_to,
            recorded_at=datetime.now(UTC),
            source_key=source_key,
            embedding=embedding,
        )
        self._session.add(mem)
        await self._session.flush()
        await self._record_revision(
            mem, action="created", actor_user_id=user_id, reason="Memory created"
        )
        await self._session.commit()
        await self._session.refresh(mem)
        return mem

    async def update_memory(
        self,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        *,
        content: str | None = None,
        status: str | None = None,
        confidence: float | None = None,
        scope: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        reason: str | None = None,
    ) -> WorkspaceMemory | None:
        mem = (
            await self._session.execute(
                select(WorkspaceMemory).where(
                    WorkspaceMemory.id == memory_id,
                    WorkspaceMemory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            return None
        action = "updated"
        if content is not None:
            mem.content = content.strip()
        if status is not None:
            mem.status = status
            if status in ("retracted", "expired", "superseded"):
                mem.embedding = None
                action = status
        if confidence is not None:
            mem.confidence = confidence
        if scope is not None and scope != mem.scope:
            mem.scope = scope
            if scope == "personal" and mem.owner_user_id is None:
                mem.owner_user_id = actor_user_id or mem.user_id
            mem.legacy_review_required = False
            action = "scope_changed"
        await self._record_revision(
            mem, action=action, actor_user_id=actor_user_id, reason=reason
        )
        await self._session.commit()
        await self._session.refresh(mem)
        return mem

    async def approve_candidate(
        self,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        *,
        scope: str | None = None,
    ) -> WorkspaceMemory | None:
        mem = (
            await self._session.execute(
                select(WorkspaceMemory).where(
                    WorkspaceMemory.id == memory_id,
                    WorkspaceMemory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            return None
        mem.status = "active"
        mem.legacy_review_required = False
        if scope is not None:
            mem.scope = scope
            if scope == "personal" and mem.owner_user_id is None:
                mem.owner_user_id = actor_user_id
        await self._record_revision(
            mem, action="approved", actor_user_id=actor_user_id, reason="Owner approved"
        )
        await self._session.commit()
        await self._session.refresh(mem)
        return mem

    async def forget_memory(
        self,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        *,
        actor_user_id: uuid.UUID | None = None,
        reason: str = "User requested forget",
    ) -> bool:
        """Retract memory, clear embedding, record tombstone, and invalidate caches."""
        mem = (
            await self._session.execute(
                select(WorkspaceMemory).where(
                    WorkspaceMemory.id == memory_id,
                    WorkspaceMemory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            return False
        mem.status = "retracted"
        mem.embedding = None
        src_key = mem.source_key or f"memory:{mem.id}"
        c_hash = content_hash(mem.content)
        existing_tomb = (
            await self._session.execute(
                select(MemoryTombstone.id).where(
                    MemoryTombstone.workspace_id == workspace_id,
                    MemoryTombstone.source_key == src_key,
                    MemoryTombstone.content_hash == c_hash,
                )
            )
        ).scalar_one_or_none()
        if existing_tomb is None:
            self._session.add(
                MemoryTombstone(
                    id=uuid.uuid4(),
                    workspace_id=workspace_id,
                    source_key=src_key,
                    content_hash=c_hash,
                    reason=reason[:200],
                )
            )
        await self._record_revision(
            mem, action="forgotten", actor_user_id=actor_user_id, reason=reason
        )
        await self._session.commit()
        try:
            from services.query_cache import QueryCacheService

            await QueryCacheService(self._session).invalidate_workspace(workspace_id)
        except Exception:
            pass
        return True

    async def delete_memory(
        self, workspace_id: uuid.UUID, memory_id: uuid.UUID
    ) -> bool:
        mem = (
            await self._session.execute(
                select(WorkspaceMemory).where(
                    WorkspaceMemory.id == memory_id,
                    WorkspaceMemory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            return False
        await self._session.delete(mem)
        await self._session.commit()
        return True

    async def list_evidence(
        self, workspace_id: uuid.UUID, memory_id: uuid.UUID
    ) -> list[MemoryEvidence]:
        rows = (
            await self._session.execute(
                select(MemoryEvidence).where(
                    MemoryEvidence.workspace_id == workspace_id,
                    MemoryEvidence.memory_id == memory_id,
                )
            )
        ).scalars().all()
        return list(rows)

    async def list_revisions(
        self, workspace_id: uuid.UUID, memory_id: uuid.UUID
    ) -> list[MemoryRevision]:
        rows = (
            await self._session.execute(
                select(MemoryRevision)
                .where(
                    MemoryRevision.workspace_id == workspace_id,
                    MemoryRevision.memory_id == memory_id,
                )
                .order_by(MemoryRevision.created_at.desc())
            )
        ).scalars().all()
        return list(rows)

    async def enqueue_outbox(
        self,
        *,
        workspace_id: uuid.UUID,
        idempotency_key: str,
        source_type: str,
        payload: dict,
        actor_user_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None,
    ) -> MemoryOutbox:
        existing = (
            await self._session.execute(
                select(MemoryOutbox).where(
                    MemoryOutbox.idempotency_key == idempotency_key
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        item = MemoryOutbox(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            project_id=project_id,
            conversation_id=conversation_id,
            idempotency_key=idempotency_key,
            source_type=source_type,
            payload=payload,
            status="pending",
            attempts=0,
        )
        self._session.add(item)
        await self._session.flush()
        return item

    async def expire_stale_memories(
        self,
        workspace_id: uuid.UUID | None = None,
        *,
        now: datetime | None = None,
    ) -> int:
        when = now or datetime.now(UTC)
        conditions = [
            WorkspaceMemory.status == "active",
            WorkspaceMemory.expires_at.is_not(None),
            WorkspaceMemory.expires_at <= when,
        ]
        if workspace_id is not None:
            conditions.append(WorkspaceMemory.workspace_id == workspace_id)
        rows = (
            await self._session.execute(select(WorkspaceMemory).where(*conditions))
        ).scalars().all()
        count = 0
        for mem in rows:
            mem.status = "expired"
            mem.embedding = None
            await self._record_revision(
                mem, action="expired", reason="TTL expires_at reached"
            )
            count += 1
        if count:
            await self._session.commit()
        return count

    async def retrieve_for_prompt(
        self,
        workspace_id: uuid.UUID,
        query_vector: list[float] | None = None,
        top_k: int = 5,
        *,
        user_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        session_id: uuid.UUID | None = None,
        query_text: str | None = None,
        memory_enabled: bool = True,
        max_tokens: int = 600,
        rule_budget_tokens: int = 200,
        as_of: datetime | None = None,
    ) -> tuple[list[WorkspaceMemory], list[WorkspaceMemory]]:
        return await retrieval.retrieve_for_prompt(
            self._session,
            workspace_id,
            query_vector,
            top_k,
            user_id=user_id,
            project_id=project_id,
            session_id=session_id,
            query_text=query_text,
            memory_enabled=memory_enabled,
            max_tokens=max_tokens,
            rule_budget_tokens=rule_budget_tokens,
            as_of=as_of,
        )

    async def reconcile_candidate(
        self,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID | None,
        candidate_content: str,
        *,
        tier: str = "semantic",
        scope: str = "workspace",
        owner_user_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        session_id: uuid.UUID | None = None,
        memory_type: str = "fact",
        importance: float = 0.5,
        valid_from: datetime | None = None,
        valid_to: datetime | None = None,
        expires_at: datetime | None = None,
        source_key: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
        embedding: list[float] | None = None,
        llm: LLMProvider | None = None,
    ) -> tuple[ReconcileDecision, WorkspaceMemory | None]:
        return await reconciliation.reconcile_candidate(
            self,
            self._session,
            workspace_id,
            user_id,
            candidate_content,
            tier=tier,
            scope=scope,
            owner_user_id=owner_user_id,
            project_id=project_id,
            session_id=session_id,
            memory_type=memory_type,
            importance=importance,
            valid_from=valid_from,
            valid_to=valid_to,
            expires_at=expires_at,
            source_key=source_key,
            source_type=source_type,
            source_id=source_id,
            embedding=embedding,
            llm=llm,
        )
