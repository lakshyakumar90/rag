"""First-party scoped memory engine: outbox, reconciliation, retrieval, lifecycle."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from dataclasses import dataclass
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
from providers.llm.types import ChatMessage
from repositories.retrieval import _cosine
from workers.tokenization import count_tokens

logger = logging.getLogger(__name__)

_MIGRATION_CUES = (
    "migrated",
    "moved",
    "switched",
    "changed",
    "updated",
    "now ",
    "replaced",
)
_NEGATION_CUES = (
    "no longer",
    "stopped using",
    "deprecated",
    "removed",
    "never use",
    "not using",
)
_REGION_RE = re.compile(r"\b[a-z]{2}-[a-z]+-\d\b", re.I)
_SECRET_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._\-]+|sk-[A-Za-z0-9_\-]{8,}|"
    r"ghp_[A-Za-z0-9]{10,}|xoxb-[A-Za-z0-9\-]{10,}|"
    r"password\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReconcileDecision:
    # ADD | CONFIRM | UPDATE | DISPUTE | RETRACT | NOOP | INVALIDATE | CANDIDATE
    action: str
    target_id: uuid.UUID | None = None
    content: str | None = None
    reason: str = ""


def _parse_json(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _token_set(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_-]{3,}", text.lower())}


def _content_hash(text: str) -> str:
    norm = " ".join(text.strip().lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def contains_secret(text: str) -> bool:
    return bool(_SECRET_RE.search(text))


class MemoryService:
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
            # Enforce personal privacy: only include personal rows owned by user_id.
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
        c_hash = _content_hash(mem.content)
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
        """Retrieve authorized, currently valid memories ranked by relevance/recency."""
        if not memory_enabled:
            return [], []

        now = as_of or datetime.now(UTC)
        scope_filters = [WorkspaceMemory.scope == "workspace"]
        if user_id is not None:
            scope_filters.append(
                (WorkspaceMemory.scope == "personal")
                & (WorkspaceMemory.owner_user_id == user_id)
            )
        if project_id is not None:
            scope_filters.append(
                (WorkspaceMemory.scope == "project")
                & (WorkspaceMemory.project_id == project_id)
            )
        if session_id is not None:
            scope_filters.append(
                (WorkspaceMemory.scope == "session")
                & (WorkspaceMemory.session_id == session_id)
            )

        stmt = select(WorkspaceMemory).where(
            WorkspaceMemory.workspace_id == workspace_id,
            WorkspaceMemory.status == "active",
            or_(*scope_filters),
        )
        active = list((await self._session.execute(stmt)).scalars().all())

        # Temporal validity and expiry filter.
        valid: list[WorkspaceMemory] = []
        for mem in active:
            exp = mem.expires_at
            if exp is not None:
                exp_utc = exp if exp.tzinfo else exp.replace(tzinfo=UTC)
                if exp_utc <= now:
                    continue
            vf = mem.valid_from
            if vf is not None:
                vf_utc = vf if vf.tzinfo else vf.replace(tzinfo=UTC)
                if vf_utc > now:
                    continue
            vt = mem.valid_to
            if vt is not None:
                vt_utc = vt if vt.tzinfo else vt.replace(tzinfo=UTC)
                if vt_utc <= now:
                    continue
            valid.append(mem)

        # Pin only authorized explicit procedural rules within their own bounded budget.
        procedural: list[WorkspaceMemory] = []
        rule_tokens = 0
        for mem in valid:
            if mem.tier == "procedural":
                tok = count_tokens(mem.content)
                if rule_tokens + tok <= rule_budget_tokens or not procedural:
                    procedural.append(mem)
                    rule_tokens += tok

        candidates = [m for m in valid if m.tier in ("semantic", "episodic")]
        q_tokens = _token_set(query_text) if query_text else set()

        def _score(mem: WorkspaceMemory) -> float:
            rel = 0.0
            if query_vector and mem.embedding:
                rel = max(0.0, _cosine(query_vector, mem.embedding))
            elif q_tokens:
                m_tokens = _token_set(mem.content)
                union = q_tokens | m_tokens
                rel = (len(q_tokens & m_tokens) / len(union)) if union else 0.0
            rec = mem.recorded_at or mem.created_at
            rec_utc = rec if rec.tzinfo else rec.replace(tzinfo=UTC)
            age_days = max(0.0, (now - rec_utc).total_seconds() / 86400.0)
            recency = 1.0 / (1.0 + age_days / 30.0)
            scope_boost = 0.05 if mem.scope in ("project", "personal") else 0.0
            return (
                0.55 * rel
                + 0.20 * float(mem.confidence)
                + 0.15 * float(mem.importance)
                + 0.10 * recency
                + scope_boost
            )

        scored = sorted(candidates, key=_score, reverse=True)
        selected: list[WorkspaceMemory] = []
        used_tokens = 0
        seen_hashes: set[str] = set()
        for mem in scored:
            if len(selected) >= top_k:
                break
            ch = _content_hash(mem.content)
            if ch in seen_hashes:
                continue
            tok = count_tokens(mem.content)
            if selected and used_tokens + tok > max_tokens:
                continue
            seen_hashes.add(ch)
            selected.append(mem)
            used_tokens += tok
        return selected, procedural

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
        """Reconcile a candidate memory against active memories in the same scope."""
        candidate = candidate_content.strip()
        if not candidate or contains_secret(candidate):
            return ReconcileDecision(action="NOOP", reason="Empty or secret"), None

        # Prevent removed-source backfills from resurrecting forgotten facts.
        if source_key:
            tomb = (
                await self._session.execute(
                    select(MemoryTombstone.id).where(
                        MemoryTombstone.workspace_id == workspace_id,
                        MemoryTombstone.source_key == source_key,
                        MemoryTombstone.content_hash == _content_hash(candidate),
                    )
                )
            ).scalar_one_or_none()
            if tomb is not None:
                return (
                    ReconcileDecision(action="NOOP", reason="Tombstoned fact"),
                    None,
                )

        existing = await self.list_memories(
            workspace_id,
            tier=tier,
            scope=scope,
            project_id=project_id,
            user_id=owner_user_id or user_id,
            include_superseded=False,
        )
        neighbors: list[tuple[float, WorkspaceMemory]] = []
        cand_tokens = _token_set(candidate)
        for mem in existing:
            if embedding and mem.embedding:
                sim = _cosine(embedding, mem.embedding)
            else:
                mem_tokens = _token_set(mem.content)
                union = cand_tokens | mem_tokens
                sim = (len(cand_tokens & mem_tokens) / len(union)) if union else 0.0
            if sim >= 0.15 or (
                _REGION_RE.search(candidate) and _REGION_RE.search(mem.content)
            ):
                neighbors.append((sim, mem))
        neighbors.sort(key=lambda pair: pair[0], reverse=True)
        top_neighbors = [mem for _, mem in neighbors[:5]]

        decision = await self._decide(candidate, top_neighbors, llm)

        if decision.action == "NOOP":
            return decision, None

        if decision.action == "CONFIRM" and decision.target_id is not None:
            target = next(
                (m for m in top_neighbors if m.id == decision.target_id), None
            )
            if target is not None:
                target.confidence = min(1.0, float(target.confidence) + 0.05)
                await self._record_revision(
                    target,
                    action="confirmed",
                    actor_user_id=user_id,
                    reason=decision.reason,
                )
                await self._session.commit()
                return decision, target

        if decision.action in ("INVALIDATE", "RETRACT") and decision.target_id:
            target = next(
                (m for m in top_neighbors if m.id == decision.target_id), None
            )
            if target is not None:
                target.status = (
                    "retracted" if decision.action == "RETRACT" else "superseded"
                )
                target.embedding = None
                await self._record_revision(
                    target,
                    action=target.status,
                    actor_user_id=user_id,
                    reason=decision.reason,
                )
                await self._session.commit()
            return decision, None

        # Out-of-order arrival: if candidate's valid_from is strictly older than
        # an existing active neighbor's valid_from, store as historical superseded.
        initial_status = "active"
        if decision.action == "CANDIDATE":
            initial_status = "candidate"
        elif decision.action == "DISPUTE":
            initial_status = "disputed"
            if decision.target_id is not None:
                target = next(
                    (m for m in top_neighbors if m.id == decision.target_id), None
                )
                if target is not None:
                    target.status = "disputed"
                    await self._record_revision(
                        target,
                        action="disputed",
                        actor_user_id=user_id,
                        reason=decision.reason,
                    )

        if valid_from is not None and top_neighbors:
            vf_utc = valid_from if valid_from.tzinfo else valid_from.replace(tzinfo=UTC)
            for n in top_neighbors:
                if n.valid_from is not None:
                    nvf = (
                        n.valid_from
                        if n.valid_from.tzinfo
                        else n.valid_from.replace(tzinfo=UTC)
                    )
                    if vf_utc < nvf:
                        initial_status = "superseded"
                        break

        resolved_owner = owner_user_id or (user_id if scope == "personal" else None)
        new_mem = WorkspaceMemory(
            workspace_id=workspace_id,
            user_id=user_id,
            scope=scope,
            owner_user_id=resolved_owner,
            project_id=project_id,
            session_id=session_id,
            tier=tier,
            memory_type=memory_type,
            content=(decision.content or candidate).strip(),
            status=initial_status,
            confidence=0.9 if initial_status == "active" else 0.5,
            confidence_provenance=(
                "llm_fallback_candidate"
                if initial_status == "candidate"
                else "reconciled"
            ),
            importance=importance,
            valid_from=valid_from,
            valid_to=valid_to,
            expires_at=expires_at,
            recorded_at=datetime.now(UTC),
            source_key=source_key,
            embedding=embedding if initial_status == "active" else None,
        )
        self._session.add(new_mem)
        await self._session.flush()

        if source_type and source_id:
            await self.add_evidence(
                memory_id=new_mem.id,
                workspace_id=workspace_id,
                source_type=source_type,
                source_id=source_id,
                quote=candidate[:500],
            )

        if (
            decision.action in ("UPDATE", "REPLACE")
            and decision.target_id is not None
            and initial_status == "active"
        ):
            target = next(
                (m for m in top_neighbors if m.id == decision.target_id), None
            )
            if target is not None:
                target.status = "superseded"
                target.superseded_by_id = new_mem.id
                await self._record_revision(
                    target,
                    action="superseded",
                    actor_user_id=user_id,
                    reason=decision.reason,
                )

        await self._record_revision(
            new_mem,
            action="created",
            actor_user_id=user_id,
            reason=decision.reason,
        )
        await self._session.commit()
        await self._session.refresh(new_mem)
        return decision, new_mem

    async def _decide(
        self,
        candidate: str,
        neighbors: list[WorkspaceMemory],
        llm: LLMProvider | None,
    ) -> ReconcileDecision:
        if not neighbors:
            return ReconcileDecision(
                action="ADD", content=candidate, reason="No prior match"
            )

        if llm is not None:
            existing_lines = "\n".join(f"- id={m.id}: {m.content}" for m in neighbors)
            prompt = (
                "You are a memory conflict reconciler.\n"
                "Compare NEW_FACT against EXISTING_MEMORIES and decide ONE action:\n"
                "- ADD: genuinely new non-contradictory fact\n"
                "- CONFIRM: confirms an existing memory (set target_id)\n"
                "- UPDATE: supersedes an existing memory (set target_id)\n"
                "- DISPUTE: contradicts without clear winner (set target_id)\n"
                "- RETRACT: negates/retracts an existing memory (set target_id)\n"
                "- NOOP: already captured identically\n"
                'Return STRICT JSON ONLY: '
                '{"action": "ADD|CONFIRM|UPDATE|DISPUTE|RETRACT|NOOP", '
                '"target_id": "<uuid or null>", "content": "<consolidated fact>", '
                '"reason": "..."}.\n\n'
                f"EXISTING_MEMORIES:\n{existing_lines}\n\nNEW_FACT: {candidate}"
            )
            try:
                resp = await llm.complete(
                    [ChatMessage(role="user", content=prompt)],
                    max_tokens=256,
                    temperature=0.0,
                )
                data = _parse_json(resp.text)
                action = str(data.get("action", "ADD")).upper()
                raw_tid = data.get("target_id")
                tid = uuid.UUID(str(raw_tid)) if raw_tid else None
                valid_actions = {
                    "ADD",
                    "CONFIRM",
                    "UPDATE",
                    "REPLACE",
                    "DISPUTE",
                    "RETRACT",
                    "NOOP",
                    "INVALIDATE",
                }
                return ReconcileDecision(
                    action=action if action in valid_actions else "CANDIDATE",
                    target_id=tid,
                    content=data.get("content") or candidate,
                    reason=str(data.get("reason") or ""),
                )
            except Exception as exc:
                # 3.4: LLM failure leaves a reviewable candidate.
                logger.warning(
                    "Memory reconciler LLM failed, queuing candidate: %s", exc
                )
                return ReconcileDecision(
                    action="CANDIDATE",
                    content=candidate,
                    reason="LLM reconciliation unavailable; queued for review",
                )

        # Deterministic heuristic for explicit/test reconciliation when llm is None
        cand_norm = " ".join(candidate.lower().split())
        cand_lower = candidate.lower()
        cand_regions = set(_REGION_RE.findall(cand_lower))
        has_migration_cue = any(cue in cand_lower for cue in _MIGRATION_CUES)
        has_negation_cue = any(cue in cand_lower for cue in _NEGATION_CUES)

        for mem in neighbors:
            mem_norm = " ".join(mem.content.lower().split())
            if cand_norm == mem_norm:
                return ReconcileDecision(
                    action="NOOP", target_id=mem.id, reason="Duplicate memory"
                )
            if has_negation_cue:
                return ReconcileDecision(
                    action="RETRACT",
                    target_id=mem.id,
                    reason="Negation cue retracts prior fact",
                )
            mem_regions = set(_REGION_RE.findall(mem.content.lower()))
            if cand_regions and mem_regions and cand_regions != mem_regions:
                return ReconcileDecision(
                    action="UPDATE",
                    target_id=mem.id,
                    content=candidate,
                    reason="Supersedes prior region/deployment fact",
                )
            if has_migration_cue:
                return ReconcileDecision(
                    action="UPDATE",
                    target_id=mem.id,
                    content=candidate,
                    reason="Supersedes prior fact via migration/update cue",
                )

        return ReconcileDecision(
            action="ADD", content=candidate, reason="Distinct fact"
        )
