"""Scoped, temporally valid memory retrieval for prompt injection."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.memory import WorkspaceMemory
from repositories.retrieval import _cosine
from services.memory.safety import content_hash, token_set
from workers.tokenization import count_tokens


async def retrieve_for_prompt(
    session: AsyncSession,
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
    active = list((await session.execute(stmt)).scalars().all())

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

    procedural: list[WorkspaceMemory] = []
    rule_tokens = 0
    for mem in valid:
        if mem.tier == "procedural":
            tok = count_tokens(mem.content)
            if rule_tokens + tok <= rule_budget_tokens or not procedural:
                procedural.append(mem)
                rule_tokens += tok

    candidates = [m for m in valid if m.tier in ("semantic", "episodic")]
    q_tokens = token_set(query_text) if query_text else set()

    def _score(mem: WorkspaceMemory) -> float:
        rel = 0.0
        if query_vector and mem.embedding:
            rel = max(0.0, _cosine(query_vector, mem.embedding))
        elif q_tokens:
            m_tokens = token_set(mem.content)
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
        ch = content_hash(mem.content)
        if ch in seen_hashes:
            continue
        tok = count_tokens(mem.content)
        if selected and used_tokens + tok > max_tokens:
            continue
        seen_hashes.add(ch)
        selected.append(mem)
        used_tokens += tok
    return selected, procedural
