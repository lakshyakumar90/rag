"""ProjectService facade composing project core, access, and working context."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from models.document import Document
from models.project import (
    Project,
    ProjectBrief,
    ProjectDecision,
    ProjectMembership,
    ProjectRevision,
    ProjectTask,
)
from services.projects import access, artifacts, core
from services.workspaces import WorkspaceContext


class ProjectService:
    """Manages projects, access intersection, working context, and revisions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def require_access(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        require_edit: bool = False,
        require_lead: bool = False,
    ) -> tuple[Project, ProjectMembership | None]:
        return await access.require_access(
            self._session,
            context,
            project_id,
            require_edit=require_edit,
            require_lead=require_lead,
        )

    async def create_project(
        self,
        context: WorkspaceContext,
        *,
        name: str,
        slug: str | None = None,
        description: str | None = None,
        visibility: str = "private",
    ) -> Project:
        return await core.create_project(
            self._session,
            context,
            name=name,
            slug=slug,
            description=description,
            visibility=visibility,
        )

    async def list_projects(self, context: WorkspaceContext) -> list[Project]:
        return await core.list_projects(self._session, context)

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
        return await core.update_project(
            self._session,
            context,
            project_id,
            expected_version=expected_version,
            name=name,
            description=description,
            status=status,
            visibility=visibility,
        )

    async def delete_project(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> None:
        await core.delete_project(self._session, context, project_id)

    async def list_members(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> list[ProjectMembership]:
        return await core.list_members(self._session, context, project_id)

    async def upsert_member(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        role: str = "editor",
    ) -> ProjectMembership:
        return await core.upsert_member(
            self._session, context, project_id, user_id=user_id, role=role
        )

    async def remove_member(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        await core.remove_member(self._session, context, project_id, user_id)

    async def link_document(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> Document:
        return await core.link_document(
            self._session, context, project_id, document_id
        )

    async def unlink_document(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> None:
        await core.unlink_document(self._session, context, project_id, document_id)

    async def visible_project_document_ids(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        requested_ids: list[uuid.UUID] | None = None,
    ) -> list[uuid.UUID]:
        return await core.visible_project_document_ids(
            self._session, context, project_id, requested_ids
        )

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
        return await artifacts.create_brief(
            self._session,
            context,
            project_id,
            summary=summary,
            origin=origin,
            evidence_refs=evidence_refs,
            approve=approve,
        )

    async def approve_brief(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        brief_id: uuid.UUID,
    ) -> ProjectBrief:
        return await artifacts.approve_brief(
            self._session, context, project_id, brief_id
        )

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
        return await artifacts.create_decision(
            self._session,
            context,
            project_id,
            kind=kind,
            title=title,
            content=content,
            origin=origin,
            evidence_refs=evidence_refs,
            approve=approve,
        )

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
        return await artifacts.update_decision(
            self._session,
            context,
            project_id,
            decision_id,
            expected_version=expected_version,
            title=title,
            content=content,
            status=status,
            evidence_refs=evidence_refs,
        )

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
        return await artifacts.create_task(
            self._session,
            context,
            project_id,
            title=title,
            description=description,
            owner_user_id=owner_user_id,
            due_date=due_date,
            origin=origin,
            evidence_refs=evidence_refs,
        )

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
        return await artifacts.update_task(
            self._session,
            context,
            project_id,
            task_id,
            expected_version=expected_version,
            title=title,
            description=description,
            state=state,
            owner_user_id=owner_user_id,
            due_date=due_date,
            approve=approve,
        )

    async def get_overview(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> dict:
        return await artifacts.get_overview(self._session, context, project_id)

    async def list_revisions(
        self, context: WorkspaceContext, project_id: uuid.UUID, *, limit: int = 50
    ) -> list[ProjectRevision]:
        return await artifacts.list_revisions(
            self._session, context, project_id, limit=limit
        )

    async def build_approved_context_block(
        self, context: WorkspaceContext, project_id: uuid.UUID
    ) -> str:
        return await artifacts.build_approved_context_block(
            self._session, context, project_id
        )
