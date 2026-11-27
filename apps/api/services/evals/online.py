"""Online eval sampling policy, redacted samples, annotations, and calibration."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.evals import EvalCase, OnlineEvalPolicy, OnlineEvalSample
from services.execution import redact_diagnostics


async def get_online_policy(
    session: AsyncSession, workspace_id: uuid.UUID
) -> OnlineEvalPolicy | None:
    return (
        await session.execute(
            select(OnlineEvalPolicy).where(
                OnlineEvalPolicy.workspace_id == workspace_id
            )
        )
    ).scalar_one_or_none()


async def upsert_online_policy(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    enabled: bool,
    sample_rate: float,
    idle_seconds: int,
    daily_budget_usd: float,
) -> OnlineEvalPolicy:
    policy = await get_online_policy(session, workspace_id)
    if policy is None:
        policy = OnlineEvalPolicy(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            enabled=enabled,
            sample_rate=sample_rate,
            idle_seconds=idle_seconds,
            daily_budget_usd=daily_budget_usd,
        )
        session.add(policy)
    else:
        policy.enabled = enabled
        policy.sample_rate = sample_rate
        policy.idle_seconds = idle_seconds
        policy.daily_budget_usd = daily_budget_usd
    await session.commit()
    await session.refresh(policy)
    return policy


async def record_online_sample(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    execution_run_id: uuid.UUID | None,
    conversation_id: uuid.UUID | None,
    question: str,
    answer: str,
    judge_score: float | None = None,
    judge_version: str = "v1",
) -> OnlineEvalSample | None:
    policy = await get_online_policy(session, workspace_id)
    if policy is None or not policy.enabled:
        return None
    sample = OnlineEvalSample(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        execution_run_id=execution_run_id,
        conversation_id=conversation_id,
        redacted_summary=redact_diagnostics({"question": question, "answer": answer})
        or {},
        judge_score=judge_score,
        judge_version=judge_version,
    )
    session.add(sample)
    await session.commit()
    await session.refresh(sample)
    return sample


async def annotate_sample(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sample_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    human_label: str,
    human_score: float,
) -> OnlineEvalSample | None:
    sample = (
        await session.execute(
            select(OnlineEvalSample).where(
                OnlineEvalSample.id == sample_id,
                OnlineEvalSample.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if sample is None:
        return None
    sample.human_label = human_label
    sample.human_score = human_score
    sample.annotated_by = actor_user_id
    await session.commit()
    await session.refresh(sample)
    return sample


async def promote_sample_to_case(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sample_id: uuid.UUID,
    dataset_id: uuid.UUID,
    *,
    question: str,
    expected_answer: str | None = None,
) -> EvalCase | None:
    sample = (
        await session.execute(
            select(OnlineEvalSample).where(
                OnlineEvalSample.id == sample_id,
                OnlineEvalSample.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if sample is None:
        return None
    case = EvalCase(
        dataset_id=dataset_id,
        workspace_id=workspace_id,
        question=question.strip(),
        expected_answer=expected_answer,
        slice_name="promoted_failure",
    )
    session.add(case)
    await session.flush()
    sample.promoted_case_id = case.id
    await session.commit()
    await session.refresh(case)
    return case


async def judge_calibration(session: AsyncSession, workspace_id: uuid.UUID) -> dict:
    rows = (
        await session.execute(
            select(OnlineEvalSample).where(
                OnlineEvalSample.workspace_id == workspace_id,
                OnlineEvalSample.human_score.is_not(None),
                OnlineEvalSample.judge_score.is_not(None),
            )
        )
    ).scalars().all()
    if not rows:
        return {
            "annotated_count": 0,
            "mean_abs_error": None,
            "agreement_rate": None,
        }
    errors = [abs(float(r.judge_score) - float(r.human_score)) for r in rows]
    agreements = [
        1
        for r in rows
        if (float(r.judge_score) >= 0.7) == (float(r.human_score) >= 0.7)
    ]
    return {
        "annotated_count": len(rows),
        "mean_abs_error": round(sum(errors) / len(errors), 4),
        "agreement_rate": round(sum(agreements) / len(rows), 4),
    }
