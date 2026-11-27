"""Project CRUD, membership, working context, task, and revision endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.dependencies import MemberContext
from core.database import get_session
from schemas.projects import (
    ProjectBriefRequest,
    ProjectBriefResponse,
    ProjectCreateRequest,
    ProjectDecisionRequest,
    ProjectDecisionResponse,
    ProjectDecisionUpdateRequest,
    ProjectMemberRequest,
    ProjectMemberResponse,
    ProjectOverviewResponse,
    ProjectResponse,
    ProjectRevisionResponse,
    ProjectTaskRequest,
    ProjectTaskResponse,
    ProjectTaskUpdateRequest,
    ProjectUpdateRequest,
)
from services.projects import ProjectService

router = APIRouter(prefix="/workspaces", tags=["projects"])


def get_project_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProjectService:
    return ProjectService(session)


@router.post(
    "/{workspace_id}/projects",
    response_model=ProjectResponse,
    status_code=201,
)
async def create_project(
    payload: ProjectCreateRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project = await service.create_project(
        context,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
        visibility=payload.visibility,
    )
    return ProjectResponse.model_validate(project)


@router.get(
    "/{workspace_id}/projects",
    response_model=list[ProjectResponse],
)
async def list_projects(
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> list[ProjectResponse]:
    rows = await service.list_projects(context)
    return [ProjectResponse.model_validate(r) for r in rows]


@router.get(
    "/{workspace_id}/projects/{project_id}/overview",
    response_model=ProjectOverviewResponse,
)
async def project_overview(
    project_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectOverviewResponse:
    data = await service.get_overview(context, project_id)
    return ProjectOverviewResponse(
        project=ProjectResponse.model_validate(data["project"]),
        approved_brief=(
            ProjectBriefResponse.model_validate(data["approved_brief"])
            if data["approved_brief"]
            else None
        ),
        draft_brief=(
            ProjectBriefResponse.model_validate(data["draft_brief"])
            if data["draft_brief"]
            else None
        ),
        decisions=[
            ProjectDecisionResponse.model_validate(d) for d in data["decisions"]
        ],
        tasks=[ProjectTaskResponse.model_validate(t) for t in data["tasks"]],
        visible_document_count=data["visible_document_count"],
        conversation_count=data["conversation_count"],
    )


@router.patch(
    "/{workspace_id}/projects/{project_id}",
    response_model=ProjectResponse,
)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdateRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project = await service.update_project(
        context,
        project_id,
        expected_version=payload.expected_version,
        name=payload.name,
        description=payload.description,
        status=payload.status,
        visibility=payload.visibility,
    )
    return ProjectResponse.model_validate(project)


@router.delete(
    "/{workspace_id}/projects/{project_id}",
    status_code=204,
)
async def delete_project(
    project_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> None:
    await service.delete_project(context, project_id)


@router.get(
    "/{workspace_id}/projects/{project_id}/members",
    response_model=list[ProjectMemberResponse],
)
async def list_project_members(
    project_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> list[ProjectMemberResponse]:
    rows = await service.list_members(context, project_id)
    return [ProjectMemberResponse.model_validate(r) for r in rows]


@router.put(
    "/{workspace_id}/projects/{project_id}/members",
    response_model=ProjectMemberResponse,
)
async def upsert_project_member(
    project_id: uuid.UUID,
    payload: ProjectMemberRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectMemberResponse:
    member = await service.upsert_member(
        context, project_id, user_id=payload.user_id, role=payload.role
    )
    return ProjectMemberResponse.model_validate(member)


@router.delete(
    "/{workspace_id}/projects/{project_id}/members/{user_id}",
    status_code=204,
)
async def remove_project_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> None:
    await service.remove_member(context, project_id, user_id)


@router.post(
    "/{workspace_id}/projects/{project_id}/documents/{document_id}",
    status_code=204,
)
async def link_document_to_project(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> None:
    await service.link_document(context, project_id, document_id)


@router.delete(
    "/{workspace_id}/projects/{project_id}/documents/{document_id}",
    status_code=204,
)
async def unlink_document_from_project(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> None:
    await service.unlink_document(context, project_id, document_id)


@router.post(
    "/{workspace_id}/projects/{project_id}/briefs",
    response_model=ProjectBriefResponse,
    status_code=201,
)
async def create_project_brief(
    project_id: uuid.UUID,
    payload: ProjectBriefRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectBriefResponse:
    brief = await service.create_brief(
        context,
        project_id,
        summary=payload.summary,
        origin=payload.origin,
        evidence_refs=payload.evidence_refs,
        approve=payload.approve,
    )
    return ProjectBriefResponse.model_validate(brief)


@router.post(
    "/{workspace_id}/projects/{project_id}/briefs/{brief_id}/approve",
    response_model=ProjectBriefResponse,
)
async def approve_project_brief(
    project_id: uuid.UUID,
    brief_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectBriefResponse:
    brief = await service.approve_brief(context, project_id, brief_id)
    return ProjectBriefResponse.model_validate(brief)


@router.post(
    "/{workspace_id}/projects/{project_id}/decisions",
    response_model=ProjectDecisionResponse,
    status_code=201,
)
async def create_project_decision(
    project_id: uuid.UUID,
    payload: ProjectDecisionRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectDecisionResponse:
    item = await service.create_decision(
        context,
        project_id,
        kind=payload.kind,
        title=payload.title,
        content=payload.content,
        origin=payload.origin,
        evidence_refs=payload.evidence_refs,
        approve=payload.approve,
    )
    return ProjectDecisionResponse.model_validate(item)


@router.patch(
    "/{workspace_id}/projects/{project_id}/decisions/{decision_id}",
    response_model=ProjectDecisionResponse,
)
async def update_project_decision(
    project_id: uuid.UUID,
    decision_id: uuid.UUID,
    payload: ProjectDecisionUpdateRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectDecisionResponse:
    item = await service.update_decision(
        context,
        project_id,
        decision_id,
        expected_version=payload.expected_version,
        title=payload.title,
        content=payload.content,
        status=payload.status,
        evidence_refs=payload.evidence_refs,
    )
    return ProjectDecisionResponse.model_validate(item)


@router.post(
    "/{workspace_id}/projects/{project_id}/tasks",
    response_model=ProjectTaskResponse,
    status_code=201,
)
async def create_project_task(
    project_id: uuid.UUID,
    payload: ProjectTaskRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectTaskResponse:
    task = await service.create_task(
        context,
        project_id,
        title=payload.title,
        description=payload.description,
        owner_user_id=payload.owner_user_id,
        due_date=payload.due_date,
        origin=payload.origin,
        evidence_refs=payload.evidence_refs,
    )
    return ProjectTaskResponse.model_validate(task)


@router.patch(
    "/{workspace_id}/projects/{project_id}/tasks/{task_id}",
    response_model=ProjectTaskResponse,
)
async def update_project_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: ProjectTaskUpdateRequest,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectTaskResponse:
    task = await service.update_task(
        context,
        project_id,
        task_id,
        expected_version=payload.expected_version,
        title=payload.title,
        description=payload.description,
        state=payload.state,
        owner_user_id=payload.owner_user_id,
        due_date=payload.due_date,
        approve=payload.approve,
    )
    return ProjectTaskResponse.model_validate(task)


@router.get(
    "/{workspace_id}/projects/{project_id}/revisions",
    response_model=list[ProjectRevisionResponse],
)
async def list_project_revisions(
    project_id: uuid.UUID,
    context: MemberContext,
    service: Annotated[ProjectService, Depends(get_project_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ProjectRevisionResponse]:
    rows = await service.list_revisions(context, project_id, limit=limit)
    return [ProjectRevisionResponse.model_validate(r) for r in rows]
