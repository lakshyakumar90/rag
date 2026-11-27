"""Tests for Phase 6 weekly update workflow and Phase 7 controlled actions."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from models import (
    Document,
    DocumentChunk,
    DocumentStatus,
    Membership,
    MembershipRole,
    ProjectArtifact,
    ProjectTask,
    User,
    Workspace,
    WorkspaceMemory,
)
from services.actions import ActionService
from services.exceptions import InvalidStateTransitionError, ProjectAccessDeniedError
from services.projects import ProjectService
from services.workflows import WeeklyUpdateWorkflowService
from services.workspaces import WorkspaceContext


async def _mk_ctx(session) -> tuple[WorkspaceContext, Workspace, User, User]:
    owner = User(
        id=uuid.uuid4(),
        email=f"wfo-{uuid.uuid4().hex[:6]}@ex.com",
        password_hash="x",
    )
    outsider = User(
        id=uuid.uuid4(),
        email=f"wfx-{uuid.uuid4().hex[:6]}@ex.com",
        password_hash="x",
    )
    session.add_all([owner, outsider])
    await session.flush()
    ws = Workspace(
        id=uuid.uuid4(),
        name="WF WS",
        slug=f"wf-{uuid.uuid4().hex[:6]}",
        created_by=owner.id,
    )
    session.add(ws)
    await session.flush()
    session.add(
        Membership(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            user_id=owner.id,
            role=MembershipRole.OWNER,
        )
    )
    await session.commit()
    ctx = WorkspaceContext(
        workspace=ws,
        user=SimpleNamespace(id=owner.id, email=owner.email),
        role=MembershipRole.OWNER,
    )
    return ctx, ws, owner, outsider


@pytest.mark.asyncio
async def test_weekly_update_idempotent_checkpoint_edit_approve_export(
    session_factory,
) -> None:
    async with session_factory() as session:
        ctx, ws, owner, _ = await _mk_ctx(session)
        proj_svc = ProjectService(session)
        project = await proj_svc.create_project(ctx, name="Weekly Delivery")

        doc = Document(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            project_id=project.id,
            uploaded_by=owner.id,
            filename="status.md",
            mime_type="text/markdown",
            size=80,
            sha256="e" * 64,
            storage_key=f"{ws.id}/status.md",
            status=DocumentStatus.READY,
        )
        session.add(doc)
        await session.flush()
        session.add(
            DocumentChunk(
                id=uuid.uuid4(),
                document_id=doc.id,
                workspace_id=ws.id,
                chunk_index=0,
                content="API latency reduced by 25%.",
            )
        )
        await proj_svc.create_decision(
            ctx,
            project.id,
            kind="decision",
            title="Launch Date",
            content="Ship June 15.",
            approve=True,
        )
        t_done = await proj_svc.create_task(ctx, project.id, title="Migrate DB")
        await proj_svc.update_task(
            ctx, project.id, t_done.id, expected_version=1, state="done"
        )
        await proj_svc.create_task(ctx, project.id, title="Publish release notes")

        wf = WeeklyUpdateWorkflowService(session)
        r1 = await wf.launch(
            ctx, project.id, idempotency_key="weekly:2026-w48"
        )
        # Duplicate delivery returns same run and never duplicates artifacts.
        r2 = await wf.launch(
            ctx, project.id, idempotency_key="weekly:2026-w48"
        )
        assert r1.id == r2.id

        _, art = await wf.execute_run(ctx, r1.id)
        # Re-executing completed run is idempotent.
        _, art2 = await wf.execute_run(ctx, r1.id)
        assert art.id == art2.id
        art_count = (
            await session.execute(
                select(func.count(ProjectArtifact.id)).where(
                    ProjectArtifact.project_id == project.id
                )
            )
        ).scalar_one()
        assert art_count == 1

        # Human edit creates v2, then approval proposes a candidate memory.
        art_v2, ver2 = await wf.edit_artifact(
            ctx,
            project.id,
            art.id,
            expected_version=1,
            sections={
                "accomplishments": ["Migrate DB (verified)"],
                "approved_decisions": ["Launch Date: Ship June 15."],
                "scope_changes": [],
                "blockers": [],
                "next_steps": ["Publish release notes"],
                "missing_information": [],
            },
            feedback_accepted=True,
        )
        assert ver2.origin == "human_edit"
        assert art_v2.current_version == 2

        approved = await wf.approve_artifact(ctx, project.id, art.id)
        assert approved.status == "approved"
        md = await wf.export_markdown(ctx, project.id, art.id)
        assert "Migrate DB (verified)" in md

        cand_mems = (
            await session.execute(
                select(WorkspaceMemory).where(
                    WorkspaceMemory.project_id == project.id,
                    WorkspaceMemory.status == "candidate",
                )
            )
        ).scalars().all()
        assert len(cand_mems) == 1


@pytest.mark.asyncio
async def test_controlled_action_approval_expiry_payload_change_and_reconcile(
    session_factory,
) -> None:
    async with session_factory() as session:
        ctx, ws, owner, outsider = await _mk_ctx(session)
        proj = await ProjectService(session).create_project(ctx, name="Actions Proj")
        svc = ActionService(session)

        req = await svc.create_draft(
            ctx,
            action_type="create_project_ticket",
            payload={"title": "Fix SLA alert"},
            idempotency_key="act:ticket:1",
            project_id=proj.id,
        )
        assert req.state == "draft"

        # Cannot execute unapproved draft.
        with pytest.raises(InvalidStateTransitionError):
            await svc.execute(ctx, req.id)

        await svc.approve(ctx, req.id, expires_in_seconds=60)
        # Payload change invalidates approval.
        req = await svc.update_draft(
            ctx, req.id, payload={"title": "Fix SLA alert v2"}
        )
        assert req.state == "draft"
        assert req.approved_payload_hash is None

        # Re-approve, then test expired approval rejection.
        await svc.approve(ctx, req.id, expires_in_seconds=60)
        with pytest.raises(InvalidStateTransitionError):
            await svc.execute(
                ctx, req.id, now=datetime.now(UTC) + timedelta(hours=2)
            )

        # Dry-run succeeds without creating ticket.
        await svc.execute(ctx, req.id, dry_run=True)
        assert req.state == "pending_approval"

        # Timeout transitions to unknown, then reconcile resolves to succeeded.
        async def timeout_exec(_r):
            raise TimeoutError("upstream timeout")

        req = await svc.execute(ctx, req.id, executor_fn=timeout_exec)
        assert req.state == "unknown"

        async def check_status(_r):
            return "succeeded", "TICKET-42"

        req = await svc.reconcile_uncertain(ctx, req.id, check_fn=check_status)
        assert req.state == "succeeded"
        assert req.external_id == "TICKET-42"

        # Execute real internal ticket creation on a fresh approved action.
        req2 = await svc.create_draft(
            ctx,
            action_type="create_project_ticket",
            payload={"title": "Approved Ticket"},
            idempotency_key="act:ticket:2",
            project_id=proj.id,
        )
        await svc.approve(ctx, req2.id)
        req2 = await svc.execute(ctx, req2.id)
        assert req2.state == "succeeded"
        task = await session.get(ProjectTask, uuid.UUID(req2.external_id))
        assert task is not None
        assert task.title == "Approved Ticket"

        # Schedule rejects unauthorized recipient outside workspace.
        with pytest.raises(ProjectAccessDeniedError):
            await svc.upsert_schedule(
                ctx,
                proj.id,
                enabled=True,
                recipient_user_ids=[outsider.id],
            )
        sched = await svc.upsert_schedule(
            ctx,
            proj.id,
            enabled=True,
            timezone="America/New_York",
            recipient_user_ids=[owner.id],
        )
        d1 = await svc.prepare_change_summary(
            proj.id, summary_payload={"changes": ["ticket-2"]}
        )
        d2 = await svc.prepare_change_summary(
            proj.id, summary_payload={"changes": ["ticket-2"]}
        )
        assert d1 is not None
        assert d2 is None  # Deduplicated!
        assert sched.timezone == "America/New_York"
