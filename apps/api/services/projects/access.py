"""Project access control, slug generation, and revision history helpers."""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.project import Project, ProjectMembership, ProjectRevision
from services.exceptions import ProjectAccessDeniedError, ProjectNotFoundError
from services.workspaces import WorkspaceContext

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    """Normalize a project name into a URL-safe slug."""
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return slug[:80] or "project"


async def get_membership(
    session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID
) -> ProjectMembership | None:
    """Return a user's explicit membership on ``project_id``, if any."""
    return (
        await session.execute(
            select(ProjectMembership).where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()


async def require_access(
    session: AsyncSession,
    context: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    require_edit: bool = False,
    require_lead: bool = False,
) -> tuple[Project, ProjectMembership | None]:
    """Enforce workspace + project membership intersection.

    Private projects require explicit ``ProjectMembership`` even for workspace
    admins. Workspace-visible projects allow any workspace member to read, while
    editing requires ``lead``/``editor`` (or workspace admin).
    """
    project = await session.get(Project, project_id)
    if project is None or project.workspace_id != context.workspace.id:
        raise ProjectNotFoundError()

    membership = await get_membership(session, project_id, context.user.id)
    ws_role = getattr(context.role, "value", context.role)

    if project.visibility == "private" and membership is None:
        raise ProjectAccessDeniedError()

    if require_lead:
        if membership is None or membership.role != "lead":
            ws_admin = (
                project.visibility == "workspace" and ws_role in ("owner", "admin")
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


async def record_revision(
    session: AsyncSession,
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
    """Append an immutable ``ProjectRevision`` audit snapshot."""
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
    session.add(rev)
    await session.flush()
    return rev
