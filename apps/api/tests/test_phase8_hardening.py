"""End-to-end acceptance scenario and Phase 8 security/hardening regression tests."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from models import (
    Document,
    DocumentChunk,
    DocumentStatus,
    Membership,
    MembershipRole,
    ProjectTask,
    User,
    Workspace,
)
from providers.llm.types import Completion, Usage
from schemas import SearchResponse, SearchResult
from services.accounting import AccountingService
from services.actions import ActionService
from services.chat import ChatService
from services.connectors import ConnectorService
from services.exceptions import ProjectAccessDeniedError, ProjectNotFoundError
from services.memory import MemoryService
from services.projects import ProjectService
from services.workflows import WeeklyUpdateWorkflowService
from services.workspaces import WorkspaceContext


@pytest.mark.asyncio
async def test_full_acceptance_scenario_and_cross_tenant_isolation(
    session_factory, master_key
) -> None:
    """Acceptance: evidence -> decision -> correction -> weekly update -> ticket."""
    async with session_factory() as session:
        user_a = User(
            id=uuid.uuid4(),
            email=f"a-{uuid.uuid4().hex[:6]}@ex.com",
            password_hash="x",
        )
        user_b = User(
            id=uuid.uuid4(),
            email=f"b-{uuid.uuid4().hex[:6]}@ex.com",
            password_hash="x",
        )
        session.add_all([user_a, user_b])
        await session.flush()

        ws_a = Workspace(
            id=uuid.uuid4(),
            name="Team A",
            slug=f"team-a-{uuid.uuid4().hex[:6]}",
            created_by=user_a.id,
        )
        ws_b = Workspace(
            id=uuid.uuid4(),
            name="Team B",
            slug=f"team-b-{uuid.uuid4().hex[:6]}",
            created_by=user_b.id,
        )
        session.add_all([ws_a, ws_b])
        await session.flush()
        session.add_all(
            [
                Membership(
                    id=uuid.uuid4(),
                    workspace_id=ws_a.id,
                    user_id=user_a.id,
                    role=MembershipRole.OWNER,
                ),
                Membership(
                    id=uuid.uuid4(),
                    workspace_id=ws_b.id,
                    user_id=user_b.id,
                    role=MembershipRole.OWNER,
                ),
            ]
        )
        await session.commit()

        ctx_a = WorkspaceContext(
            workspace=ws_a,
            user=SimpleNamespace(id=user_a.id, email=user_a.email),
            role=MembershipRole.OWNER,
        )
        ctx_b = WorkspaceContext(
            workspace=ws_b,
            user=SimpleNamespace(id=user_b.id, email=user_b.email),
            role=MembershipRole.OWNER,
        )

        # 1. Connect project evidence (encrypted credentials + versioned doc).
        proj_svc = ProjectService(session)
        project = await proj_svc.create_project(ctx_a, name="Q4 Launch")
        conn_svc = ConnectorService(session)
        conn = await conn_svc.create_connection(
            workspace_id=ws_a.id,
            connector_type="github",
            name="Launch Repo",
            token="ghp_secret_9999",
            project_id=project.id,
            created_by=user_a.id,
        )
        assert "ghp_secret_9999" not in (conn.encrypted_credentials or "")

        doc = Document(
            id=uuid.uuid4(),
            workspace_id=ws_a.id,
            project_id=project.id,
            uploaded_by=user_a.id,
            filename="launch.md",
            mime_type="text/markdown",
            size=60,
            sha256="f" * 64,
            storage_key=f"{ws_a.id}/launch.md",
            status=DocumentStatus.READY,
        )
        session.add(doc)
        await session.flush()
        chunk = DocumentChunk(
            id=uuid.uuid4(),
            document_id=doc.id,
            workspace_id=ws_a.id,
            chunk_index=0,
            content="Launch readiness checklist complete.",
        )
        session.add(chunk)
        await session.commit()

        # 2. Record launch decision and correct it later in memory.
        await proj_svc.create_decision(
            ctx_a,
            project.id,
            kind="decision",
            title="Launch Window",
            content="Target July 10.",
            approve=True,
        )
        mem_svc = MemoryService(session)
        await mem_svc.reconcile_candidate(
            ws_a.id,
            user_a.id,
            "We deploy on AWS us-east-1.",
            tier="semantic",
            scope="project",
            project_id=project.id,
        )
        await mem_svc.reconcile_candidate(
            ws_a.id,
            user_a.id,
            "We migrated to AWS eu-central-1.",
            tier="semantic",
            scope="project",
            project_id=project.id,
        )

        # 3. Open a new chat: recalls current approved decision & corrected memory.
        captured_prompts: list[str] = []

        class StubProvider:
            async def complete(self, messages, **kwargs):
                captured_prompts.append(messages[0].content)
                return Completion(
                    text="Target July 10 in eu-central-1 [1].",
                    finish_reason="stop",
                    usage=Usage(input_tokens=50, output_tokens=12),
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
                            chunk_id=chunk.id,
                            document_id=doc.id,
                            filename="launch.md",
                            text=chunk.content,
                            score=0.95,
                            page_number=1,
                            heading_path=[],
                        )
                    ],
                    retrieval_ms=5.0,
                    reranked=False,
                    cache_hit=False,
                )
            ),
        )
        chat = ChatService(retrieval)
        chat._create_provider = AsyncMock(return_value=StubProvider())
        chat_resp = await chat.answer(
            ctx_a,
            "What is the launch plan?",
            provider_name="ollama",
            project_id=project.id,
        )
        assert chat_resp.run_id is not None
        assert "Target July 10." in captured_prompts[0]
        assert "eu-central-1" in captured_prompts[0]
        assert "us-east-1" not in captured_prompts[0]

        # 4. Draft weekly update, human edit, and approve.
        wf = WeeklyUpdateWorkflowService(session)
        run = await wf.launch(ctx_a, project.id, idempotency_key="acc:w1")
        _, art = await wf.execute_run(ctx_a, run.id)
        await wf.edit_artifact(
            ctx_a,
            project.id,
            art.id,
            expected_version=1,
            sections={
                "accomplishments": ["Checklist complete"],
                "approved_decisions": ["Launch Window: Target July 10."],
                "scope_changes": [],
                "blockers": [],
                "next_steps": ["Create release ticket"],
                "missing_information": [],
            },
            feedback_accepted=True,
        )
        approved_art = await wf.approve_artifact(ctx_a, project.id, art.id)
        assert approved_art.status == "approved"

        # 5. Create one explicitly approved project ticket.
        act_svc = ActionService(session)
        act = await act_svc.create_draft(
            ctx_a,
            action_type="create_project_ticket",
            payload={"title": "Release readiness sign-off"},
            idempotency_key="acc:ticket:1",
            project_id=project.id,
        )
        await act_svc.approve(ctx_a, act.id)
        act = await act_svc.execute(ctx_a, act.id)
        assert act.state == "succeeded"
        created_task = await session.get(ProjectTask, uuid.UUID(act.external_id))
        assert created_task is not None

        # 6. Accounting ledger reconciled chat cost/tokens.
        ledger = await AccountingService(session).ledger_summary(ws_a.id)
        assert ledger["events"] == 1
        assert ledger["input_tokens"] == 50
        assert ledger["output_tokens"] == 12

        # 7. Cross-tenant isolation: Team B cannot access Team A's project or memories.
        with pytest.raises((ProjectNotFoundError, ProjectAccessDeniedError)):
            await proj_svc.get_overview(ctx_b, project.id)
        b_mems = await mem_svc.list_memories(ws_b.id)
        assert b_mems == []
        drill = await conn_svc.verify_restore_drill(ws_a.id)
        assert drill["active_credentials_verified"] == 1
