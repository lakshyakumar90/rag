"""Tests for Phase 4 production-equivalent evaluation workbench."""

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from models import (
    Document,
    DocumentChunk,
    DocumentStatus,
    ExecutionRun,
    Membership,
    MembershipRole,
    Message,
    User,
    Workspace,
)
from providers.llm.types import Completion, Usage
from services.evals import EvalService
from services.workspaces import WorkspaceContext


class _DummyEmbed:
    dimension = 4

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    async def embed_query(self, text: str) -> list[float]:
        return [1.0, 0.0, 0.0, 0.0]


@pytest.mark.asyncio
async def test_eval_routes_through_chat_service_without_persisting_conv(
    session_factory,
) -> None:
    async with session_factory() as session:
        user = User(id=uuid.uuid4(), email="ev@example.com", password_hash="x")
        session.add(user)
        await session.flush()
        ws = Workspace(
            id=uuid.uuid4(),
            name="Eval WB",
            slug=f"eval-wb-{uuid.uuid4().hex[:6]}",
            created_by=user.id,
        )
        session.add(ws)
        await session.flush()
        doc = Document(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            uploaded_by=user.id,
            filename="spec.md",
            mime_type="text/markdown",
            size=40,
            sha256="c" * 64,
            storage_key=f"{ws.id}/spec.md",
            status=DocumentStatus.READY,
        )
        session.add(doc)
        await session.flush()
        chunk = DocumentChunk(
            id=uuid.uuid4(),
            document_id=doc.id,
            workspace_id=ws.id,
            chunk_index=0,
            content="The release date is June 1.",
            embedding=[1.0, 0.0, 0.0, 0.0],
        )
        session.add(chunk)
        await session.commit()

        ctx = WorkspaceContext(
            workspace=ws,
            user=SimpleNamespace(id=user.id, email=user.email),
            role=MembershipRole.OWNER,
        )
        svc = EvalService(session)
        ds = await svc.create_dataset(ws.id, user.id, "Release QA")
        await svc.add_case(
            ws.id,
            ds.id,
            question="When is release?",
            expected_answer="June 1",
            expected_document_ids=[str(doc.id)],
            slice_name="dates",
        )
        await svc.add_case(
            ws.id,
            ds.id,
            question="Unanswerable question?",
            expected_abstention=True,
            slice_name="abstention",
        )

        class StubLLM:
            async def complete(self, messages, **kwargs):
                return Completion(
                    text="The release date is June 1 [1].",
                    finish_reason="stop",
                    usage=Usage(input_tokens=20, output_tokens=8),
                )

            async def close(self):
                return None

        run = await svc.create_run(ws.id, ds.id, top_k=5)
        completed = await svc.execute_run(
            run.id, ctx, _DummyEmbed(), llm=StubLLM()  # type: ignore[arg-type]
        )
        assert completed.status == "completed"
        assert completed.config_snapshot is not None
        assert completed.config_snapshot["llm_mode"] == "live"

        _, results = await svc.get_run_with_results(ws.id, run.id)
        assert len(results) == 2
        assert results[0].execution_run_id is not None
        assert results[0].metric_statuses["correctness"] == "measured"
        assert results[1].metric_statuses["correctness"] == "not_applicable"
        assert results[1].metric_statuses["abstention"] == "measured"

        # Shared ExecutionPolicy(persist_conversation=False) created no Message rows.
        msg_count = (
            await session.execute(select(func.count(Message.id)))
        ).scalar_one()
        assert msg_count == 0
        exec_count = (
            await session.execute(
                select(func.count(ExecutionRun.id)).where(
                    ExecutionRun.workspace_id == ws.id
                )
            )
        ).scalar_one()
        assert exec_count == 2


@pytest.mark.asyncio
async def test_paired_comparison_gates_online_sampling_and_calibration(
    session_factory,
) -> None:
    async with session_factory() as session:
        user = User(id=uuid.uuid4(), email="cal@example.com", password_hash="x")
        session.add(user)
        await session.flush()
        ws = Workspace(
            id=uuid.uuid4(),
            name="Cal WB",
            slug=f"cal-wb-{uuid.uuid4().hex[:6]}",
            created_by=user.id,
        )
        session.add(ws)
        await session.flush()
        session.add(
            Membership(
                id=uuid.uuid4(),
                workspace_id=ws.id,
                user_id=user.id,
                role=MembershipRole.OWNER,
            )
        )
        await session.commit()

        ctx = WorkspaceContext(
            workspace=ws,
            user=SimpleNamespace(id=user.id, email=user.email),
            role=MembershipRole.OWNER,
        )
        svc = EvalService(session)
        ds = await svc.create_dataset(ws.id, user.id, "Compare Set")
        await svc.add_case(ws.id, ds.id, question="Q1", slice_name="core")

        r1 = await svc.create_run(ws.id, ds.id)
        await svc.execute_run(r1.id, ctx, _DummyEmbed())
        r2 = await svc.create_run(ws.id, ds.id)
        await svc.execute_run(r2.id, ctx, _DummyEmbed())

        cmp = await svc.compare_runs(
            ws.id, r1.id, r2.id, min_recall=0.5, min_faithfulness=0.5
        )
        assert "slices" in cmp
        assert "core" in cmp["slices"]
        assert cmp["release_gate_passed"] is True

        # Online evals require consent (disabled -> returns None).
        s_none = await svc.record_online_sample(
            ws.id,
            execution_run_id=None,
            conversation_id=None,
            question="Secret?",
            answer="Ans",
            judge_score=0.9,
        )
        assert s_none is None

        await svc.upsert_online_policy(
            ws.id,
            enabled=True,
            sample_rate=1.0,
            idle_seconds=60,
            daily_budget_usd=5.0,
        )
        sample = await svc.record_online_sample(
            ws.id,
            execution_run_id=None,
            conversation_id=None,
            question="My question?",
            answer="My answer",
            judge_score=0.85,
        )
        assert sample is not None
        assert sample.redacted_summary["question"]["redacted"] is True

        await svc.annotate_sample(
            ws.id,
            sample.id,
            actor_user_id=user.id,
            human_label="pass",
            human_score=0.9,
        )
        promoted = await svc.promote_sample_to_case(
            ws.id, sample.id, ds.id, question="Promoted failure?"
        )
        assert promoted is not None

        cal = await svc.judge_calibration(ws.id)
        assert cal["annotated_count"] == 1
        assert cal["agreement_rate"] == 1.0
