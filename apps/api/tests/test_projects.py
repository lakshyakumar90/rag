"""Tests for projects, memberships, working context, revisions, and chat scoping."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from models import (
    Document,
    DocumentStatus,
    Membership,
    MembershipRole,
    ProjectRevision,
    User,
    Workspace,
)
from providers.llm.types import Completion, Usage
from schemas import SearchResponse, SearchResult
from services.chat import ChatService
from services.workspaces import WorkspaceContext


async def _setup_workspace(session) -> tuple[Workspace, User, User]:
    owner = User(
        id=uuid.uuid4(),
        email=f"own-{uuid.uuid4().hex[:6]}@ex.com",
        password_hash="x",
    )
    member = User(
        id=uuid.uuid4(),
        email=f"mem-{uuid.uuid4().hex[:6]}@ex.com",
        password_hash="x",
    )
    session.add_all([owner, member])
    await session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Proj WS",
        slug=f"proj-ws-{uuid.uuid4().hex[:6]}",
        created_by=owner.id,
    )
    session.add(ws)
    await session.flush()

    session.add_all(
        [
            Membership(
                id=uuid.uuid4(),
                workspace_id=ws.id,
                user_id=owner.id,
                role=MembershipRole.OWNER,
            ),
            Membership(
                id=uuid.uuid4(),
                workspace_id=ws.id,
                user_id=member.id,
                role=MembershipRole.MEMBER,
            ),
        ]
    )
    await session.commit()
    return ws, owner, member


@pytest.mark.asyncio
async def test_project_isolation_membership_removal_and_acl_intersection(
    client, session_factory
) -> None:
    from core.security import create_access_token

    async with session_factory() as session:
        ws, owner, member = await _setup_workspace(session)
        doc_restricted = Document(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            uploaded_by=owner.id,
            filename="secret.pdf",
            mime_type="application/pdf",
            size=100,
            sha256="a" * 64,
            storage_key=f"{ws.id}/secret.pdf",
            status=DocumentStatus.READY,
            restricted=True,
        )
        doc_open = Document(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            uploaded_by=owner.id,
            filename="public.md",
            mime_type="text/markdown",
            size=50,
            sha256="b" * 64,
            storage_key=f"{ws.id}/public.md",
            status=DocumentStatus.READY,
            restricted=False,
        )
        session.add_all([doc_restricted, doc_open])
        await session.commit()

    owner_h = {"Authorization": f"Bearer {create_access_token(owner.id)}"}
    member_h = {"Authorization": f"Bearer {create_access_token(member.id)}"}

    # Owner creates a private project.
    r_create = await client.post(
        f"/api/v1/workspaces/{ws.id}/projects",
        headers=owner_h,
        json={"name": "Alpha Launch", "visibility": "private"},
    )
    assert r_create.status_code == 201
    proj_id = r_create.json()["id"]

    # Member cannot see or access private project before being added.
    r_list_mem = await client.get(
        f"/api/v1/workspaces/{ws.id}/projects", headers=member_h
    )
    assert r_list_mem.status_code == 200
    assert r_list_mem.json() == []

    r_ov_denied = await client.get(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/overview",
        headers=member_h,
    )
    assert r_ov_denied.status_code == 403

    # Owner links both docs; restricted doc must NOT become visible to member.
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/documents/{doc_restricted.id}",
            headers=owner_h,
        )
    ).status_code == 204
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/documents/{doc_open.id}",
            headers=owner_h,
        )
    ).status_code == 204

    # Add member as project editor.
    r_add = await client.put(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/members",
        headers=owner_h,
        json={"user_id": str(member.id), "role": "editor"},
    )
    assert r_add.status_code == 200

    # Member sees overview, but visible_document_count is 1 (only doc_open).
    r_ov = await client.get(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/overview",
        headers=member_h,
    )
    assert r_ov.status_code == 200
    assert r_ov.json()["visible_document_count"] == 1

    # Remove member -> access immediately revoked.
    r_del = await client.delete(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/members/{member.id}",
        headers=owner_h,
    )
    assert r_del.status_code == 204

    r_ov_after = await client.get(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/overview",
        headers=member_h,
    )
    assert r_ov_after.status_code == 403


@pytest.mark.asyncio
async def test_brief_approval_concurrency_task_transitions_and_revisions(
    client, session_factory
) -> None:
    from core.security import create_access_token

    async with session_factory() as session:
        ws, owner, _ = await _setup_workspace(session)

    owner_h = {"Authorization": f"Bearer {create_access_token(owner.id)}"}
    r_proj = await client.post(
        f"/api/v1/workspaces/{ws.id}/projects",
        headers=owner_h,
        json={"name": "Weekly Update"},
    )
    proj_id = r_proj.json()["id"]

    # Machine suggestion cannot self-approve on creation.
    r_sugg = await client.post(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/briefs",
        headers=owner_h,
        json={
            "summary": "Unverified suggestion",
            "origin": "machine_suggestion",
            "approve": True,
        },
    )
    assert r_sugg.status_code == 201
    assert r_sugg.json()["status"] == "draft"
    sugg_id = r_sugg.json()["id"]

    # Human brief approved directly -> status="approved".
    r_b1 = await client.post(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/briefs",
        headers=owner_h,
        json={"summary": "Approved brief v2", "origin": "human", "approve": True},
    )
    assert r_b1.status_code == 201
    assert r_b1.json()["status"] == "approved"
    assert r_b1.json()["version"] == 2

    # Approving the earlier suggestion supersedes v2.
    r_app = await client.post(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/briefs/{sugg_id}/approve",
        headers=owner_h,
    )
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "approved"

    # Task creation, valid transition, invalid transition, and version conflict.
    r_task = await client.post(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/tasks",
        headers=owner_h,
        json={"title": "Draft weekly update"},
    )
    assert r_task.status_code == 201
    task_id = r_task.json()["id"]
    assert r_task.json()["version"] == 1

    # Valid transition open -> done.
    r_done = await client.patch(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/tasks/{task_id}",
        headers=owner_h,
        json={"expected_version": 1, "state": "done"},
    )
    assert r_done.status_code == 200
    assert r_done.json()["state"] == "done"
    assert r_done.json()["version"] == 2

    # Stale expected_version=1 -> 409 VERSION_CONFLICT.
    r_conflict = await client.patch(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/tasks/{task_id}",
        headers=owner_h,
        json={"expected_version": 1, "title": "Stale edit"},
    )
    assert r_conflict.status_code == 409

    # Invalid transition done -> in_progress -> 400 INVALID_STATE_TRANSITION.
    r_bad_trans = await client.patch(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/tasks/{task_id}",
        headers=owner_h,
        json={"expected_version": 2, "state": "in_progress"},
    )
    assert r_bad_trans.status_code == 400

    # Revision history recorded all mutations.
    r_revs = await client.get(
        f"/api/v1/workspaces/{ws.id}/projects/{proj_id}/revisions",
        headers=owner_h,
    )
    assert r_revs.status_code == 200
    assert len(r_revs.json()) >= 5


@pytest.mark.asyncio
async def test_chat_injects_only_approved_project_context(session_factory) -> None:
    from services.projects import ProjectService

    async with session_factory() as session:
        ws, owner, _ = await _setup_workspace(session)
        ctx = WorkspaceContext(
            workspace=ws,
            user=SimpleNamespace(id=owner.id, email=owner.email),
            role=MembershipRole.OWNER,
        )
        proj_svc = ProjectService(session)
        project = await proj_svc.create_project(ctx, name="Beta Release")
        await proj_svc.create_brief(
            ctx, project.id, summary="Approved beta goal.", origin="human", approve=True
        )
        await proj_svc.create_brief(
            ctx,
            project.id,
            summary="Unapproved machine draft.",
            origin="machine_suggestion",
            approve=False,
        )
        await proj_svc.create_decision(
            ctx,
            project.id,
            kind="decision",
            title="DB Engine",
            content="Use pgvector.",
            origin="human",
            approve=True,
        )
        await proj_svc.create_decision(
            ctx,
            project.id,
            kind="decision",
            title="Unapproved",
            content="Do not inject me.",
            origin="machine_suggestion",
            approve=False,
        )

        captured_prompts: list[str] = []

        class FakeProvider:
            async def complete(self, messages, **kwargs):
                captured_prompts.append(messages[0].content)
                return Completion(
                    text="Beta goal is approved [1].",
                    finish_reason="stop",
                    usage=Usage(input_tokens=20, output_tokens=5),
                )

            async def close(self):
                return None

        retrieval = SimpleNamespace(
            _session=session,
            search=AsyncMock(
                return_value=SearchResponse(
                    answer=None,
                    answerable=True,
                    threshold=0.15,
                    items=[
                        SearchResult(
                            chunk_id=uuid.uuid4(),
                            document_id=uuid.uuid4(),
                            filename="beta.md",
                            text="Beta details.",
                            score=0.9,
                            page_number=1,
                            heading_path=[],
                        )
                    ],
                    retrieval_ms=3.0,
                    reranked=False,
                    cache_hit=False,
                )
            ),
        )
        chat = ChatService(retrieval)
        chat._create_provider = AsyncMock(return_value=FakeProvider())
        await chat.answer(ctx, "Status?", provider_name="ollama", project_id=project.id)

        assert len(captured_prompts) == 1
        sys_prompt = captured_prompts[0]
        assert "Approved beta goal." in sys_prompt
        assert "Use pgvector." in sys_prompt
        assert "Unapproved machine draft." not in sys_prompt
        assert "Do not inject me." not in sys_prompt

        revs = (
            await session.execute(
                select(ProjectRevision).where(
                    ProjectRevision.project_id == project.id
                )
            )
        ).scalars().all()
        assert len(revs) >= 4
