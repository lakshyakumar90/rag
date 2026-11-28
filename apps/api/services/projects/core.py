"""Project CRUD, membership management, and document linking."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.document import Document
from models.membership import Membership
from models.project import Project, ProjectMembership
from services.document_access import DocumentAccessService
from services.exceptions import (
    DocumentNotFoundError,
    ProjectAccessDeniedError,
    ProjectSlugExistsError,
    VersionConflictError,
)
from services.projects.access import (
    get_membership,
    record_revision,
    require_access,
    slugify,
)
from services.workspaces import WorkspaceContext


async def create_project(
    session: AsyncSession,
    context: WorkspaceContext,
    *,
    name: str,
    slug: str | None = None,
    description: str | None = None,
    visibility: str = "private",
) -> Project:
    resolved_slug = slugify(slug or name)
    existing = (
        await session.execute(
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
    session.add(project)
    await session.flush()

    session.add(
        ProjectMembership(
            id=uuid.uuid4(),
            project_id=project.id,
            workspace_id=context.workspace.id,
            user_id=context.user.id,
            role="lead",
        )
    )
    await record_revision(
        session,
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
    await session.commit()
    await session.refresh(project)
    return project


async def list_projects(
    session: AsyncSession, context: WorkspaceContext
) -> list[Project]:
    member_project_ids = select(ProjectMembership.project_id).where(
        ProjectMembership.workspace_id == context.workspace.id,
        ProjectMembership.user_id == context.user.id,
    )
    stmt = (
        select(Project)
        .where(
            Project.workspace_id == context.workspace.id,
            (Project.visibility == "workspace") | (Project.id.in_(member_project_ids)),
        )
        .order_by(Project.updated_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def update_project(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    expected_version: int,
    name: str | None = None,
    description: str | None = None,
    status: str | None = None,
    visibility: str | None = None,
) -> Project:
    project, _ = await require_access(
        session, context, project_id, require_lead=True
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
    await record_revision(
        session,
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
    await session.commit()
    await session.refresh(project)
    return project


async def delete_project(
    session: AsyncSession, context: WorkspaceContext, project_id: uuid.UUID
) -> None:
    project, _ = await require_access(
        session, context, project_id, require_lead=True
    )
    await session.delete(project)
    await session.commit()


async def list_members(
    session: AsyncSession, context: WorkspaceContext, project_id: uuid.UUID
) -> list[ProjectMembership]:
    await require_access(session, context, project_id)
    rows = (
        await session.execute(
            select(ProjectMembership).where(
                ProjectMembership.project_id == project_id
            )
        )
    ).scalars().all()
    return list(rows)


async def upsert_member(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    user_id: uuid.UUID,
    role: str = "editor",
) -> ProjectMembership:
    project, _ = await require_access(
        session, context, project_id, require_lead=True
    )
    # User must already belong to the parent workspace.
    ws_member = (
        await session.execute(
            select(Membership.id).where(
                Membership.workspace_id == project.workspace_id,
                Membership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if ws_member is None:
        raise ProjectAccessDeniedError()

    membership = await get_membership(session, project_id, user_id)
    if membership is None:
        membership = ProjectMembership(
            id=uuid.uuid4(),
            project_id=project_id,
            workspace_id=project.workspace_id,
            user_id=user_id,
            role=role,
        )
        session.add(membership)
    else:
        membership.role = role
    await session.commit()
    await session.refresh(membership)
    return membership


async def remove_member(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    await require_access(session, context, project_id, require_lead=True)
    await session.execute(
        delete(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
        )
    )
    await session.commit()


async def link_document(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
) -> Document:
    """Link a document to a project without broadening its ACL grants."""
    await require_access(session, context, project_id, require_edit=True)
    ws_role = str(getattr(context.role, "value", context.role))
    can_read = await DocumentAccessService(session).can_access(
        context.workspace.id, context.user.id, ws_role, document_id
    )
    if not can_read:
        raise DocumentNotFoundError()
    doc = await session.get(Document, document_id)
    if doc is None or doc.workspace_id != context.workspace.id:
        raise DocumentNotFoundError()
    doc.project_id = project_id
    await session.commit()
    await session.refresh(doc)
    return doc


async def unlink_document(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
) -> None:
    await require_access(session, context, project_id, require_edit=True)
    doc = await session.get(Document, document_id)
    if doc is not None and doc.project_id == project_id:
        doc.project_id = None
        await session.commit()


async def visible_project_document_ids(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    requested_ids: list[uuid.UUID] | None = None,
) -> list[uuid.UUID]:
    """Return document IDs in ``project_id`` visible to ``context.user``."""
    await require_access(session, context, project_id)
    ws_role = str(getattr(context.role, "value", context.role))
    visible = await DocumentAccessService(session).visible_document_ids(
        context.workspace.id, context.user.id, ws_role
    )
    stmt = select(Document.id).where(
        Document.workspace_id == context.workspace.id,
        (Document.project_id == project_id) | (Document.project_id.is_(None)),
    )
    project_doc_ids = list((await session.execute(stmt)).scalars().all())
    if visible is not None:
        allowed = set(visible)
        project_doc_ids = [d for d in project_doc_ids if d in allowed]
    if requested_ids:
        req = set(requested_ids)
        project_doc_ids = [d for d in project_doc_ids if d in req]
    return project_doc_ids
