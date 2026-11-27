"""Project briefs, decisions, tasks, overview, and approved prompt context."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.conversation import Conversation
from models.project import (
    Project,
    ProjectBrief,
    ProjectDecision,
    ProjectRevision,
    ProjectTask,
)
from services.exceptions import (
    InvalidStateTransitionError,
    ProjectNotFoundError,
    VersionConflictError,
)
from services.projects.access import record_revision, require_access
from services.projects.core import visible_project_document_ids
from services.workspaces import WorkspaceContext

_TASK_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "blocked", "done", "cancelled"},
    "in_progress": {"open", "blocked", "done", "cancelled"},
    "blocked": {"open", "in_progress", "done", "cancelled"},
    "done": {"open"},
    "cancelled": {"open"},
}


async def _supersede_approved_briefs(
    session: AsyncSession, project_id: uuid.UUID
) -> None:
    rows = (
        await session.execute(
            select(ProjectBrief).where(
                ProjectBrief.project_id == project_id,
                ProjectBrief.status == "approved",
            )
        )
    ).scalars().all()
    for row in rows:
        row.status = "superseded"


async def create_brief(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    summary: str,
    origin: str = "human",
    evidence_refs: list[dict] | None = None,
    approve: bool = False,
) -> ProjectBrief:
    await require_access(session, context, project_id, require_edit=True)
    max_ver = (
        await session.execute(
            select(func.coalesce(func.max(ProjectBrief.version), 0)).where(
                ProjectBrief.project_id == project_id
            )
        )
    ).scalar_one()
    next_ver = int(max_ver) + 1
    now = datetime.now(UTC)
    # Machine suggestions cannot self-approve on creation.
    is_approved = approve and origin == "human"
    if is_approved:
        await _supersede_approved_briefs(session, project_id)
    brief = ProjectBrief(
        id=uuid.uuid4(),
        project_id=project_id,
        workspace_id=context.workspace.id,
        version=next_ver,
        summary=summary.strip(),
        status="approved" if is_approved else "draft",
        origin=origin,
        created_by=context.user.id,
        approved_by=context.user.id if is_approved else None,
        approved_at=now if is_approved else None,
        evidence_refs=evidence_refs,
    )
    session.add(brief)
    await session.flush()
    await record_revision(
        session,
        project_id=project_id,
        workspace_id=context.workspace.id,
        entity_type="brief",
        entity_id=brief.id,
        version=next_ver,
        action="approved" if is_approved else "created",
        actor_user_id=context.user.id,
        origin=origin,
        snapshot={
            "version": next_ver,
            "status": brief.status,
            "origin": origin,
            "summary": brief.summary,
        },
    )
    await session.commit()
    await session.refresh(brief)
    return brief


async def approve_brief(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    brief_id: uuid.UUID,
) -> ProjectBrief:
    await require_access(session, context, project_id, require_edit=True)
    brief = await session.get(ProjectBrief, brief_id)
    if brief is None or brief.project_id != project_id:
        raise ProjectNotFoundError()
    await _supersede_approved_briefs(session, project_id)
    brief.status = "approved"
    brief.approved_by = context.user.id
    brief.approved_at = datetime.now(UTC)
    await record_revision(
        session,
        project_id=project_id,
        workspace_id=context.workspace.id,
        entity_type="brief",
        entity_id=brief.id,
        version=brief.version,
        action="approved",
        actor_user_id=context.user.id,
        origin="human",
        snapshot={"version": brief.version, "status": "approved"},
    )
    await session.commit()
    await session.refresh(brief)
    return brief


async def create_decision(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    kind: str,
    title: str,
    content: str,
    origin: str = "human",
    evidence_refs: list[dict] | None = None,
    approve: bool = False,
) -> ProjectDecision:
    await require_access(session, context, project_id, require_edit=True)
    is_approved = approve and origin == "human"
    now = datetime.now(UTC)
    item = ProjectDecision(
        id=uuid.uuid4(),
        project_id=project_id,
        workspace_id=context.workspace.id,
        kind=kind,
        title=title.strip(),
        content=content.strip(),
        status="approved" if is_approved else "proposed",
        origin=origin,
        version=1,
        created_by=context.user.id,
        approved_by=context.user.id if is_approved else None,
        approved_at=now if is_approved else None,
        evidence_refs=evidence_refs,
    )
    session.add(item)
    await session.flush()
    await record_revision(
        session,
        project_id=project_id,
        workspace_id=context.workspace.id,
        entity_type="decision",
        entity_id=item.id,
        version=1,
        action="approved" if is_approved else "created",
        actor_user_id=context.user.id,
        origin=origin,
        snapshot={
            "kind": item.kind,
            "title": item.title,
            "status": item.status,
            "origin": item.origin,
        },
    )
    await session.commit()
    await session.refresh(item)
    return item


async def update_decision(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    decision_id: uuid.UUID,
    *,
    expected_version: int,
    title: str | None = None,
    content: str | None = None,
    status: str | None = None,
    evidence_refs: list[dict] | None = None,
) -> ProjectDecision:
    await require_access(session, context, project_id, require_edit=True)
    item = await session.get(ProjectDecision, decision_id)
    if item is None or item.project_id != project_id:
        raise ProjectNotFoundError()
    if item.version != expected_version:
        raise VersionConflictError()
    if title is not None:
        item.title = title.strip()
    if content is not None:
        item.content = content.strip()
    if status is not None:
        item.status = status
        if status == "approved":
            item.approved_by = context.user.id
            item.approved_at = datetime.now(UTC)
    if evidence_refs is not None:
        item.evidence_refs = evidence_refs
    item.version += 1
    await record_revision(
        session,
        project_id=project_id,
        workspace_id=context.workspace.id,
        entity_type="decision",
        entity_id=item.id,
        version=item.version,
        action="updated",
        actor_user_id=context.user.id,
        origin="human",
        snapshot={
            "title": item.title,
            "status": item.status,
            "version": item.version,
        },
    )
    await session.commit()
    await session.refresh(item)
    return item


async def create_task(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    title: str,
    description: str | None = None,
    owner_user_id: uuid.UUID | None = None,
    due_date: datetime | None = None,
    origin: str = "human",
    evidence_refs: list[dict] | None = None,
) -> ProjectTask:
    await require_access(session, context, project_id, require_edit=True)
    now = datetime.now(UTC)
    is_human = origin == "human"
    task = ProjectTask(
        id=uuid.uuid4(),
        project_id=project_id,
        workspace_id=context.workspace.id,
        title=title.strip(),
        description=description,
        state="open",
        owner_user_id=owner_user_id,
        due_date=due_date,
        origin=origin,
        approved_by=context.user.id if is_human else None,
        approved_at=now if is_human else None,
        version=1,
        evidence_refs=evidence_refs,
    )
    session.add(task)
    await session.flush()
    await record_revision(
        session,
        project_id=project_id,
        workspace_id=context.workspace.id,
        entity_type="task",
        entity_id=task.id,
        version=1,
        action="created",
        actor_user_id=context.user.id,
        origin=origin,
        snapshot={"title": task.title, "state": task.state, "origin": origin},
    )
    await session.commit()
    await session.refresh(task)
    return task


async def update_task(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    *,
    expected_version: int,
    title: str | None = None,
    description: str | None = None,
    state: str | None = None,
    owner_user_id: uuid.UUID | None = None,
    due_date: datetime | None = None,
    approve: bool = False,
) -> ProjectTask:
    await require_access(session, context, project_id, require_edit=True)
    task = await session.get(ProjectTask, task_id)
    if task is None or task.project_id != project_id:
        raise ProjectNotFoundError()
    if task.version != expected_version:
        raise VersionConflictError()
    action = "updated"
    if state is not None and state != task.state:
        allowed = _TASK_TRANSITIONS.get(task.state, set())
        if state not in allowed:
            raise InvalidStateTransitionError()
        task.state = state
        action = "state_changed"
    if title is not None:
        task.title = title.strip()
    if description is not None:
        task.description = description
    if owner_user_id is not None:
        task.owner_user_id = owner_user_id
    if due_date is not None:
        task.due_date = due_date
    if approve:
        task.approved_by = context.user.id
        task.approved_at = datetime.now(UTC)
        action = "approved"
    task.version += 1
    await record_revision(
        session,
        project_id=project_id,
        workspace_id=context.workspace.id,
        entity_type="task",
        entity_id=task.id,
        version=task.version,
        action=action,
        actor_user_id=context.user.id,
        origin="human",
        snapshot={
            "title": task.title,
            "state": task.state,
            "version": task.version,
        },
    )
    await session.commit()
    await session.refresh(task)
    return task


async def get_overview(
    session: AsyncSession, context: WorkspaceContext, project_id: uuid.UUID
) -> dict:
    project, _ = await require_access(session, context, project_id)
    briefs = (
        await session.execute(
            select(ProjectBrief)
            .where(ProjectBrief.project_id == project_id)
            .order_by(ProjectBrief.version.desc())
        )
    ).scalars().all()
    approved_brief = next((b for b in briefs if b.status == "approved"), None)
    draft_brief = next((b for b in briefs if b.status == "draft"), None)

    decisions = (
        await session.execute(
            select(ProjectDecision)
            .where(ProjectDecision.project_id == project_id)
            .order_by(ProjectDecision.updated_at.desc())
        )
    ).scalars().all()
    tasks = (
        await session.execute(
            select(ProjectTask)
            .where(ProjectTask.project_id == project_id)
            .order_by(ProjectTask.updated_at.desc())
        )
    ).scalars().all()
    visible_docs = await visible_project_document_ids(session, context, project_id)
    conv_count = (
        await session.execute(
            select(func.count(Conversation.id)).where(
                Conversation.project_id == project_id
            )
        )
    ).scalar_one()
    return {
        "project": project,
        "approved_brief": approved_brief,
        "draft_brief": draft_brief,
        "decisions": list(decisions),
        "tasks": list(tasks),
        "visible_document_count": len(visible_docs),
        "conversation_count": int(conv_count),
    }


async def list_revisions(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    limit: int = 50,
) -> list[ProjectRevision]:
    await require_access(session, context, project_id)
    rows = (
        await session.execute(
            select(ProjectRevision)
            .where(ProjectRevision.project_id == project_id)
            .order_by(ProjectRevision.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return list(rows)


async def build_approved_context_block(
    session: AsyncSession, context: WorkspaceContext, project_id: uuid.UUID
) -> str:
    """Build a prompt block from ONLY human-approved brief, decisions, and tasks."""
    overview = await get_overview(session, context, project_id)
    project: Project = overview["project"]
    approved_brief: ProjectBrief | None = overview["approved_brief"]
    approved_decisions = [
        d
        for d in overview["decisions"]
        if d.status == "approved" and d.kind in ("decision", "constraint")
    ]
    open_tasks = [
        t
        for t in overview["tasks"]
        if t.state in ("open", "in_progress", "blocked") and t.approved_by is not None
    ]
    lines = [f'<approved_project_context project="{project.name}">']
    if approved_brief is not None:
        lines.append(
            f"Approved Brief (v{approved_brief.version}): {approved_brief.summary}"
        )
    if approved_decisions:
        lines.append("Approved Decisions & Constraints:")
        for d in approved_decisions[:10]:
            lines.append(f"- [{d.kind}] {d.title}: {d.content}")
    if open_tasks:
        lines.append("Active Approved Tasks:")
        for t in open_tasks[:10]:
            lines.append(f"- [{t.state}] {t.title}")
    lines.append("</approved_project_context>")
    return "\n".join(lines) if len(lines) > 2 else ""
