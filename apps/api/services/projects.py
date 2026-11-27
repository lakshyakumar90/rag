"""Project CRUD, membership/access intersection, briefs, decisions, and tasks."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.conversation import Conversation
from models.document import Document
from models.membership import Membership
from models.project import (
    Project,
    ProjectBrief,
    ProjectDecision,
    ProjectMembership,
    ProjectRevision,
    ProjectTask,
)
from services.document_access import DocumentAccessService
from services.exceptions import (
    DocumentNotFoundError,
    InvalidStateTransitionError,
    ProjectAccessDeniedError,
    ProjectNotFoundError,
    ProjectSlugExistsError,
    VersionConflictError,
)
from services.workspaces import WorkspaceContext

_SLUG_RE = re.compile(r"[^a-z0-9]+")

_TASK_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "blocked", "done", "cancelled"},
    "in_progress": {"open", "blocked", "done", "cancelled"},
    "blocked": {"open", "in_progress", "done", "cancelled"},
    "done": {"open"},
    "cancelled": {"open"},
}


def _slugify(name: str) -> str:
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return slug[:80] or "project"


class ProjectService:
    """Manages projects, access intersection, working context, and revisions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _membership(
        self, project_id: uuid.UUID, user_id: uuid.UUID
    ) -> ProjectMembership | None:
        return (
            await self._session.execute(
                select(ProjectMembership).where(
                    ProjectMembership.project_id == project_id,
                    ProjectMembership.user_id == user_id,
                )
            )
        ).scalar_one_or_none()

    async def require_access(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        require_edit: bool = False,
        require_lead: bool = False,
    ) -> tuple[Project, ProjectMembership | None]:
        """Enforce workspace + project membership intersection.

        Private projects require explicit ``ProjectMembership`` even for
        workspace admins. Workspace-visible projects allow any workspace member
        to read, while editing requires ``lead``/``editor`` (or workspace admin).
        """
        project = await self._session.get(Project, project_id)
        if project is None or project.workspace_id != context.workspace.id:
            raise ProjectNotFoundError()

        membership = await self._membership(project_id, context.user.id)
        ws_role = getattr(context.role, "value", context.role)

        if project.visibility == "private" and membership is None:
            raise ProjectAccessDeniedError()

        if require_lead:
            if membership is None or membership.role != "lead":
                ws_admin = (
                    project.visibility == "workspace"
                    and ws_role in ("owner", "admin")
                )
                if not ws_admin:
                    raise ProjectAccessDeniedError()
        elif require_edit:
            if membership is not None:
                if membership.role not in ("lead", "editor"):
                    raise ProjectAccessDeniedError()
            elif ws_role not in ("owner", "admin"):
                raise ProjectAccessDeniedError()

        return project, membership

    async def _record_revision(
        self,
        *,
        project_id: uuid.UUID,
        workspace_id: uuid.UUID,
        entity_type: str,
        entity_id: uuid.UUID,
        version: int,
        action: str,
        actor_user_id: uuid.UUID | None,
        origin: str,
        snapshot: dict,
    ) -> ProjectRevision:
        rev = ProjectRevision(
            id=uuid.uuid4(),
            project_id=project_id,
            workspace_id=workspace_id,
            entity_type=entity_type,
            entity_id=entity_id,
            version=version,
            action=action,
            actor_user_id=actor_user_id,
            origin=origin,
            snapshot=snapshot,
        )
        self._session.add(rev)
        await self._session.flush()
        return rev

    async def create_project(
        self,
        context: WorkspaceContext,
        *,
        name: str,
        slug: str | None = None,
        description: str | None = None,
        visibility: str = "private",
    ) -> Project:
        resolved_slug = _slugify(slug or name)
        existing = (
            await self._session.execute(
                select(Project.id).where(
                    Project.workspace_id == context.workspace.id,
                    Project.slug == resolved_slug,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ProjectSlugExistsError()

        project = Project(
            id=uuid.uuid4(),
            workspace_id=context.workspace.id,
            name=name.strip(),
            slug=resolved_slug,
            description=description,
            status="active",
            visibility=visibility,
            created_by=context.user.id,
            version=1,
        )
        self._session.add(project)
        await self._session.flush()

        self._session.add(
            ProjectMembership(
                id=uuid.uuid4(),
                project_id=project.id,
                workspace_id=context.workspace.id,
                user_id=context.user.id,
                role="lead",
            )
        )
        await self._record_revision(
            project_id=project.id,
            workspace_id=context.workspace.id,
            entity_type="project",
            entity_id=project.id,
            version=1,
            action="created",
            actor_user_id=context.user.id,
            origin="human",
            snapshot={
                "name": project.name,
                "slug": project.slug,
                "visibility": project.visibility,
                "status": project.status,
            },
        )
        await self._session.commit()
        await self._session.refresh(project)
        return project

    async def list_projects(self, context: WorkspaceContext) -> list[Project]:
        member_project_ids = select(ProjectMembership.project_id).where(
            ProjectMembership.workspace_id == context.workspace.id,
            ProjectMembership.user_id == context.user.id,
        )
        stmt = (
            select(Project)
            .where(
                Project.workspace_id == context.workspace.id,
                (Project.visibility == "workspace")
                | (Project.id.in_(member_project_ids)),
            )
            .order_by(Project.updated_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def update_project(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        expected_version: int,
        name: str | None = None,
        description: str | None = None,
        status: str | None = None,
        visibility: str | None = None,
    ) -> Project:
        project, _ = await self.require_access(
            context, project_id, require_lead=True
        )
        if project.version != expected_version:
            raise VersionConflictError()
        if name is not None:
            project.name = name.strip()
        if description is not None:
            project.description = description
        if status is not None:
            project.status = status
        if visibility is not None:
            project.visibility = visibility
        project.version += 1
        await self._record_revision(
            project_id=project.id,
            workspace_id=project.workspace_id,
            entity_type="project",
            entity_id=project.id,
            version=project.version,
            action="updated",
            actor_user_id=context.user.id,
            origin="human",
            snapshot={
                "name": project.name,
                "visibility": project.visibility,
                "status": project.status,
            },
        )
        await self._session.commit()
        await self._session.refresh(project)
        return project

    async def delete_project(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> None:
        project, _ = await self.require_access(
            context, project_id, require_lead=True
        )
        await self._session.delete(project)
        await self._session.commit()

    async def list_members(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> list[ProjectMembership]:
        await self.require_access(context, project_id)
        rows = (
            await self._session.execute(
                select(ProjectMembership).where(
                    ProjectMembership.project_id == project_id
                )
            )
        ).scalars().all()
        return list(rows)

    async def upsert_member(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        role: str = "editor",
    ) -> ProjectMembership:
        project, _ = await self.require_access(
            context, project_id, require_lead=True
        )
        # User must already belong to the parent workspace.
        ws_member = (
            await self._session.execute(
                select(Membership.id).where(
                    Membership.workspace_id == project.workspace_id,
                    Membership.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if ws_member is None:
            raise ProjectAccessDeniedError()

        membership = await self._membership(project_id, user_id)
        if membership is None:
            membership = ProjectMembership(
                id=uuid.uuid4(),
                project_id=project_id,
                workspace_id=project.workspace_id,
                user_id=user_id,
                role=role,
            )
            self._session.add(membership)
        else:
            membership.role = role
        await self._session.commit()
        await self._session.refresh(membership)
        return membership

    async def remove_member(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        await self.require_access(context, project_id, require_lead=True)
        await self._session.execute(
            delete(ProjectMembership).where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == user_id,
            )
        )
        await self._session.commit()

    async def link_document(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> Document:
        """Link a document to a project without broadening its ACL grants."""
        await self.require_access(context, project_id, require_edit=True)
        ws_role = str(getattr(context.role, "value", context.role))
        can_read = await DocumentAccessService(self._session).can_access(
            context.workspace.id, context.user.id, ws_role, document_id
        )
        if not can_read:
            raise DocumentNotFoundError()
        doc = await self._session.get(Document, document_id)
        if doc is None or doc.workspace_id != context.workspace.id:
            raise DocumentNotFoundError()
        doc.project_id = project_id
        await self._session.commit()
        await self._session.refresh(doc)
        return doc

    async def unlink_document(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> None:
        await self.require_access(context, project_id, require_edit=True)
        doc = await self._session.get(Document, document_id)
        if doc is not None and doc.project_id == project_id:
            doc.project_id = None
            await self._session.commit()

    async def visible_project_document_ids(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        requested_ids: list[uuid.UUID] | None = None,
    ) -> list[uuid.UUID]:
        """Return document IDs in ``project_id`` visible to ``context.user``."""
        await self.require_access(context, project_id)
        ws_role = str(getattr(context.role, "value", context.role))
        visible = await DocumentAccessService(self._session).visible_document_ids(
            context.workspace.id, context.user.id, ws_role
        )
        stmt = select(Document.id).where(
            Document.workspace_id == context.workspace.id,
            Document.project_id == project_id,
        )
        project_doc_ids = list((await self._session.execute(stmt)).scalars().all())
        if visible is not None:
            allowed = set(visible)
            project_doc_ids = [d for d in project_doc_ids if d in allowed]
        if requested_ids:
            req = set(requested_ids)
            project_doc_ids = [d for d in project_doc_ids if d in req]
        return project_doc_ids

    async def create_brief(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        summary: str,
        origin: str = "human",
        evidence_refs: list[dict] | None = None,
        approve: bool = False,
    ) -> ProjectBrief:
        await self.require_access(context, project_id, require_edit=True)
        max_ver = (
            await self._session.execute(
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
            await self._supersede_approved_briefs(project_id)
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
        self._session.add(brief)
        await self._session.flush()
        await self._record_revision(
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
        await self._session.commit()
        await self._session.refresh(brief)
        return brief

    async def _supersede_approved_briefs(self, project_id: uuid.UUID) -> None:
        rows = (
            await self._session.execute(
                select(ProjectBrief).where(
                    ProjectBrief.project_id == project_id,
                    ProjectBrief.status == "approved",
                )
            )
        ).scalars().all()
        for row in rows:
            row.status = "superseded"

    async def approve_brief(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        brief_id: uuid.UUID,
    ) -> ProjectBrief:
        await self.require_access(context, project_id, require_edit=True)
        brief = await self._session.get(ProjectBrief, brief_id)
        if brief is None or brief.project_id != project_id:
            raise ProjectNotFoundError()
        await self._supersede_approved_briefs(project_id)
        brief.status = "approved"
        brief.approved_by = context.user.id
        brief.approved_at = datetime.now(UTC)
        await self._record_revision(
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
        await self._session.commit()
        await self._session.refresh(brief)
        return brief

    async def create_decision(
        self,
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
        await self.require_access(context, project_id, require_edit=True)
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
        self._session.add(item)
        await self._session.flush()
        await self._record_revision(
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
        await self._session.commit()
        await self._session.refresh(item)
        return item

    async def update_decision(
        self,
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
        await self.require_access(context, project_id, require_edit=True)
        item = await self._session.get(ProjectDecision, decision_id)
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
        await self._record_revision(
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
        await self._session.commit()
        await self._session.refresh(item)
        return item

    async def create_task(
        self,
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
        await self.require_access(context, project_id, require_edit=True)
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
        self._session.add(task)
        await self._session.flush()
        await self._record_revision(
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
        await self._session.commit()
        await self._session.refresh(task)
        return task

    async def update_task(
        self,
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
        await self.require_access(context, project_id, require_edit=True)
        task = await self._session.get(ProjectTask, task_id)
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
        await self._record_revision(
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
        await self._session.commit()
        await self._session.refresh(task)
        return task

    async def get_overview(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> dict:
        project, _ = await self.require_access(context, project_id)
        briefs = (
            await self._session.execute(
                select(ProjectBrief)
                .where(ProjectBrief.project_id == project_id)
                .order_by(ProjectBrief.version.desc())
            )
        ).scalars().all()
        approved_brief = next((b for b in briefs if b.status == "approved"), None)
        draft_brief = next((b for b in briefs if b.status == "draft"), None)

        decisions = (
            await self._session.execute(
                select(ProjectDecision)
                .where(ProjectDecision.project_id == project_id)
                .order_by(ProjectDecision.updated_at.desc())
            )
        ).scalars().all()
        tasks = (
            await self._session.execute(
                select(ProjectTask)
                .where(ProjectTask.project_id == project_id)
                .order_by(ProjectTask.updated_at.desc())
            )
        ).scalars().all()
        visible_docs = await self.visible_project_document_ids(context, project_id)
        conv_count = (
            await self._session.execute(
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
        self, context: WorkspaceContext, project_id: uuid.UUID, *, limit: int = 50
    ) -> list[ProjectRevision]:
        await self.require_access(context, project_id)
        rows = (
            await self._session.execute(
                select(ProjectRevision)
                .where(ProjectRevision.project_id == project_id)
                .order_by(ProjectRevision.created_at.desc())
                .limit(limit)
            )
        ).scalars().all()
        return list(rows)

    async def build_approved_context_block(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> str:
        """Build a prompt block from ONLY human-approved brief, decisions, and tasks."""
        overview = await self.get_overview(context, project_id)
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
            if t.state in ("open", "in_progress", "blocked")
            and t.approved_by is not None
        ]
        lines = [f"<approved_project_context project=\"{project.name}\">"]
        if approved_brief is not None:
            lines.append(
                f"Approved Brief (v{approved_brief.version}): "
                f"{approved_brief.summary}"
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
