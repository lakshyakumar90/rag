"""Memory conflict reconciliation (LLM-backed with safe candidate fallback)."""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.memory import MemoryTombstone, WorkspaceMemory
from providers.llm.base import LLMProvider
from providers.llm.types import ChatMessage
from repositories.retrieval import _cosine
from services.evals.metrics import extract_json_object
from services.memory.safety import contains_secret, content_hash, token_set

if TYPE_CHECKING:
    from services.memory.service import MemoryService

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


@dataclass(frozen=True)
class ReconcileDecision:
    # ADD | CONFIRM | UPDATE | DISPUTE | RETRACT | NOOP | INVALIDATE | CANDIDATE
    action: str
    target_id: uuid.UUID | None = None
    content: str | None = None
    reason: str = ""


async def decide_reconciliation(
    candidate: str,
    neighbors: list[WorkspaceMemory],
    llm: LLMProvider | None,
) -> ReconcileDecision:
    """Choose reconciliation action via LLM or deterministic fallback."""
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
            data = extract_json_object(resp.text)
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
            logger.warning("Memory reconciler LLM failed, queuing candidate: %s", exc)
            return ReconcileDecision(
                action="CANDIDATE",
                content=candidate,
                reason="LLM reconciliation unavailable; queued for review",
            )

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

    return ReconcileDecision(action="ADD", content=candidate, reason="Distinct fact")


async def reconcile_candidate(
    service: MemoryService,
    session: AsyncSession,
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

    if source_key:
        tomb = (
            await session.execute(
                select(MemoryTombstone.id).where(
                    MemoryTombstone.workspace_id == workspace_id,
                    MemoryTombstone.source_key == source_key,
                    MemoryTombstone.content_hash == content_hash(candidate),
                )
            )
        ).scalar_one_or_none()
        if tomb is not None:
            return ReconcileDecision(action="NOOP", reason="Tombstoned fact"), None

    existing = await service.list_memories(
        workspace_id,
        tier=tier,
        scope=scope,
        project_id=project_id,
        user_id=owner_user_id or user_id,
        include_superseded=False,
    )
    neighbors: list[tuple[float, WorkspaceMemory]] = []
    cand_tokens = token_set(candidate)
    for mem in existing:
        if embedding and mem.embedding:
            sim = _cosine(embedding, mem.embedding)
        else:
            mem_tokens = token_set(mem.content)
            union = cand_tokens | mem_tokens
            sim = (len(cand_tokens & mem_tokens) / len(union)) if union else 0.0
        if sim >= 0.15 or (
            _REGION_RE.search(candidate) and _REGION_RE.search(mem.content)
        ):
            neighbors.append((sim, mem))
    neighbors.sort(key=lambda pair: pair[0], reverse=True)
    top_neighbors = [mem for _, mem in neighbors[:5]]

    decision = await decide_reconciliation(candidate, top_neighbors, llm)

    if decision.action == "NOOP":
        return decision, None

    if decision.action == "CONFIRM" and decision.target_id is not None:
        target = next(
            (m for m in top_neighbors if m.id == decision.target_id), None
        )
        if target is not None:
            target.confidence = min(1.0, float(target.confidence) + 0.05)
            await service._record_revision(
                target,
                action="confirmed",
                actor_user_id=user_id,
                reason=decision.reason,
            )
            await session.commit()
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
            await service._record_revision(
                target,
                action=target.status,
                actor_user_id=user_id,
                reason=decision.reason,
            )
            await session.commit()
        return decision, None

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
                await service._record_revision(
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
    session.add(new_mem)
    await session.flush()

    if source_type and source_id:
        await service.add_evidence(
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
            await service._record_revision(
                target,
                action="superseded",
                actor_user_id=user_id,
                reason=decision.reason,
            )

    await service._record_revision(
        new_mem,
        action="created",
        actor_user_id=user_id,
        reason=decision.reason,
    )
    await session.commit()
    await session.refresh(new_mem)
    return decision, new_mem
