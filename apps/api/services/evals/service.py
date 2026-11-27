"""EvalService: dataset/case persistence, suite execution, and run comparison."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.prompting import build_context
from models.evals import (
    EvalCase,
    EvalDataset,
    EvalResult,
    EvalRun,
    OnlineEvalPolicy,
    OnlineEvalSample,
)
from providers.embeddings import EmbeddingProvider
from providers.llm.base import LLMProvider
from providers.rerank import Reranker
from services.evals import online
from services.evals.judge import (
    evaluate_answer_relevancy,
    evaluate_citation_accuracy,
    evaluate_faithfulness,
)
from services.evals.metrics import (
    compute_mrr,
    compute_ndcg_at_k,
    compute_recall_at_k,
    token_overlap,
)
from services.qdrant_index import QdrantIndexService
from services.retrieval import RetrievalService
from services.workspaces import WorkspaceContext


class EvalService:
    """Manages eval datasets, cases, runs, comparisons, and online calibration."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_dataset(
        self,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID | None,
        name: str,
        description: str | None = None,
    ) -> EvalDataset:
        dataset = EvalDataset(
            workspace_id=workspace_id,
            created_by=user_id,
            name=name.strip(),
            description=description,
        )
        self._session.add(dataset)
        await self._session.commit()
        await self._session.refresh(dataset)
        return dataset

    async def list_datasets(
        self, workspace_id: uuid.UUID
    ) -> list[tuple[EvalDataset, int]]:
        stmt = (
            select(EvalDataset, func.count(EvalCase.id))
            .outerjoin(EvalCase, EvalCase.dataset_id == EvalDataset.id)
            .where(EvalDataset.workspace_id == workspace_id)
            .group_by(EvalDataset.id)
            .order_by(EvalDataset.created_at.desc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], int(row[1])) for row in rows]

    async def add_case(
        self,
        workspace_id: uuid.UUID,
        dataset_id: uuid.UUID,
        question: str,
        expected_answer: str | None = None,
        expected_document_ids: list[str] | None = None,
        expected_chunk_ids: list[str] | None = None,
        expected_keywords: list[str] | None = None,
        source_message_id: uuid.UUID | None = None,
        slice_name: str | None = None,
        suite_type: str = "qa",
        expected_abstention: bool | None = None,
        project_id: uuid.UUID | None = None,
        persona_user_id: uuid.UUID | None = None,
    ) -> EvalCase:
        case = EvalCase(
            dataset_id=dataset_id,
            workspace_id=workspace_id,
            question=question.strip(),
            expected_answer=expected_answer,
            expected_document_ids=expected_document_ids,
            expected_chunk_ids=expected_chunk_ids,
            expected_keywords=expected_keywords,
            source_message_id=source_message_id,
            slice_name=slice_name,
            suite_type=suite_type,
            expected_abstention=expected_abstention,
            project_id=project_id,
            persona_user_id=persona_user_id,
        )
        self._session.add(case)
        await self._session.commit()
        await self._session.refresh(case)
        return case

    async def list_cases(
        self, workspace_id: uuid.UUID, dataset_id: uuid.UUID
    ) -> list[EvalCase]:
        stmt = (
            select(EvalCase)
            .where(
                EvalCase.workspace_id == workspace_id,
                EvalCase.dataset_id == dataset_id,
            )
            .order_by(EvalCase.created_at.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create_run(
        self,
        workspace_id: uuid.UUID,
        dataset_id: uuid.UUID,
        top_k: int = 5,
        *,
        repetitions: int = 1,
        config_snapshot: dict | None = None,
    ) -> EvalRun:
        cases = await self.list_cases(workspace_id, dataset_id)
        run = EvalRun(
            dataset_id=dataset_id,
            workspace_id=workspace_id,
            status="pending",
            top_k=top_k,
            total_cases=len(cases) * repetitions,
            completed_cases=0,
            repetitions=repetitions,
            config_snapshot=config_snapshot,
        )
        self._session.add(run)
        await self._session.commit()
        await self._session.refresh(run)
        return run

    async def execute_run(
        self,
        run_id: uuid.UUID,
        context: WorkspaceContext,
        embeddings: EmbeddingProvider,
        llm: LLMProvider | None = None,
        judge_llm: LLMProvider | None = None,
        reranker: Reranker | None = None,
        indexer: QdrantIndexService | None = None,
    ) -> EvalRun:
        from core.config import get_settings
        from services.chat import ChatService
        from services.execution import ExecutionPolicy

        run = await self._session.get(EvalRun, run_id)
        if run is None:
            raise ValueError(f"EvalRun {run_id} not found")

        settings = get_settings()
        if run.config_snapshot is None:
            run.config_snapshot = {
                "top_k": run.top_k,
                "embedding_profile": getattr(
                    context.workspace, "active_embedding_profile", None
                )
                or settings.embedding_profile,
                "rerank_enabled": settings.rerank_enabled,
                "llm_mode": "live" if llm is not None else "offline_extractive",
            }
        run.status = "running"
        await self._session.commit()

        retrieval = RetrievalService(self._session, embeddings, reranker, indexer)
        chat_svc = ChatService(retrieval)
        eval_policy = ExecutionPolicy(
            persist_conversation=False,
            allow_external_writes=False,
            allow_memory_outbox=False,
            record_usage=True,
        )
        cases = await self.list_cases(run.workspace_id, run.dataset_id)
        reps = max(1, int(getattr(run, "repetitions", 1) or 1))
        run.total_cases = len(cases) * reps

        recalls: list[float] = []
        mrrs: list[float] = []
        ndcgs: list[float] = []
        faiths: list[float] = []
        relevs: list[float] = []
        cites: list[float] = []

        try:
            for rep in range(1, reps + 1):
                for case in cases:
                    t0 = time.perf_counter()
                    case_exec_run_id: uuid.UUID | None = None
                    if llm is not None:
                        chat_resp = await chat_svc.answer(
                            context,
                            case.question,
                            top_k=run.top_k,
                            project_id=case.project_id,
                            policy=eval_policy,
                            llm_override=llm,
                        )
                        answer = chat_resp.answer
                        case_exec_run_id = chat_resp.run_id
                        retrieved_doc_ids = [
                            str(s.document_id) for s in chat_resp.sources
                        ]
                        retrieved_chunk_ids = [
                            str(s.chunk_id) for s in chat_resp.sources
                        ]
                        source_map = {
                            s.number: (s.excerpt or "") for s in chat_resp.sources
                        }
                        context_text = "\n".join(
                            s.excerpt or "" for s in chat_resp.sources
                        )
                        is_answerable = chat_resp.answerable
                    else:
                        search_res = await retrieval.search(
                            context, case.question, top_k=run.top_k
                        )
                        retrieved_doc_ids = [
                            str(item.document_id) for item in search_res.items
                        ]
                        retrieved_chunk_ids = [
                            str(item.chunk_id) for item in search_res.items
                        ]
                        built = build_context(search_res.items, token_budget=2000)
                        source_map = {src.number: src.text for src in built.sources}
                        context_text = built.text
                        is_answerable = search_res.answerable
                        if not search_res.answerable:
                            answer = "I don't know"
                        else:
                            answer = (
                                f"{built.sources[0].text[:300]} [1]"
                                if built.sources
                                else "I don't know"
                            )

                    if case.expected_chunk_ids:
                        recall = compute_recall_at_k(
                            retrieved_chunk_ids, case.expected_chunk_ids, run.top_k
                        )
                        mrr = compute_mrr(
                            retrieved_chunk_ids, case.expected_chunk_ids
                        )
                        ndcg = compute_ndcg_at_k(
                            retrieved_chunk_ids, case.expected_chunk_ids, run.top_k
                        )
                    else:
                        expected_docs = case.expected_document_ids or []
                        recall = compute_recall_at_k(
                            retrieved_doc_ids, expected_docs, run.top_k
                        )
                        mrr = compute_mrr(retrieved_doc_ids, expected_docs)
                        ndcg = compute_ndcg_at_k(
                            retrieved_doc_ids, expected_docs, run.top_k
                        )

                    faith = await evaluate_faithfulness(
                        answer, context_text, judge_llm
                    )
                    relev = await evaluate_answer_relevancy(
                        case.question, answer, judge_llm
                    )
                    cite = await evaluate_citation_accuracy(
                        answer, source_map, judge_llm
                    )

                    metric_statuses: dict[str, str] = {}
                    correctness_score: float | None = None
                    completeness_score: float | None = None
                    if case.expected_answer:
                        correctness_score = token_overlap(answer, case.expected_answer)
                        completeness_score = correctness_score
                        metric_statuses["correctness"] = "measured"
                    else:
                        metric_statuses["correctness"] = "not_applicable"

                    abstention_score: float | None = None
                    if case.expected_abstention is not None:
                        abstained = (not is_answerable) or (
                            answer.strip().lower() == "i don't know"
                        )
                        abstention_score = (
                            1.0 if abstained == case.expected_abstention else 0.0
                        )
                        metric_statuses["abstention"] = "measured"
                    else:
                        metric_statuses["abstention"] = "not_applicable"

                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    passed = (
                        recall >= 0.5
                        and faith.score >= 0.7
                        and cite.score >= 0.7
                        and (abstention_score is None or abstention_score >= 1.0)
                    )
                    row = EvalResult(
                        run_id=run.id,
                        case_id=case.id,
                        workspace_id=run.workspace_id,
                        question=case.question,
                        generated_answer=answer,
                        retrieved_document_ids=retrieved_doc_ids,
                        retrieved_chunk_ids=retrieved_chunk_ids,
                        recall_at_k=recall,
                        mrr=mrr,
                        ndcg_at_k=ndcg,
                        faithfulness=faith.score,
                        answer_relevancy=relev.score,
                        citation_accuracy=cite.score,
                        correctness_score=correctness_score,
                        completeness_score=completeness_score,
                        abstention_score=abstention_score,
                        metric_statuses=metric_statuses,
                        execution_run_id=case_exec_run_id,
                        repetition=rep,
                        judge_reasoning={
                            "faithfulness": faith.reasoning,
                            "answer_relevancy": relev.reasoning,
                            "citation_accuracy": cite.reasoning,
                        },
                        passed=passed,
                        latency_ms=elapsed_ms,
                    )
                    self._session.add(row)
                    recalls.append(recall)
                    mrrs.append(mrr)
                    ndcgs.append(ndcg)
                    faiths.append(faith.score)
                    relevs.append(relev.score)
                    cites.append(cite.score)
                    run.completed_cases += 1

            def _avg(vals: list[float]) -> float | None:
                return round(sum(vals) / len(vals), 4) if vals else None

            run.recall_at_k = _avg(recalls)
            run.mrr = _avg(mrrs)
            run.ndcg_at_k = _avg(ndcgs)
            run.faithfulness = _avg(faiths)
            run.answer_relevancy = _avg(relevs)
            run.citation_accuracy = _avg(cites)
            run.status = "completed"
            run.completed_at = datetime.now(UTC)
            await self._session.commit()
            await self._session.refresh(run)
            return run
        except Exception as exc:
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"[:2000]
            await self._session.commit()
            raise

    async def list_runs(self, workspace_id: uuid.UUID) -> list[EvalRun]:
        stmt = (
            select(EvalRun)
            .where(EvalRun.workspace_id == workspace_id)
            .order_by(EvalRun.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_run_with_results(
        self, workspace_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[EvalRun | None, list[EvalResult]]:
        run = (
            await self._session.execute(
                select(EvalRun).where(
                    EvalRun.id == run_id, EvalRun.workspace_id == workspace_id
                )
            )
        ).scalar_one_or_none()
        if run is None:
            return None, []
        results = list(
            (
                await self._session.execute(
                    select(EvalResult)
                    .where(EvalResult.run_id == run.id)
                    .order_by(EvalResult.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        return run, results

    async def compare_runs(
        self,
        workspace_id: uuid.UUID,
        baseline_run_id: uuid.UUID,
        candidate_run_id: uuid.UUID,
        *,
        min_recall: float = 0.0,
        min_faithfulness: float = 0.0,
        max_pass_rate_drop: float = 0.05,
    ) -> dict:
        """Paired case-level comparison with slice breakdowns and release gates."""
        base_run, base_results = await self.get_run_with_results(
            workspace_id, baseline_run_id
        )
        cand_run, cand_results = await self.get_run_with_results(
            workspace_id, candidate_run_id
        )
        if base_run is None or cand_run is None:
            raise ValueError("Both baseline and candidate runs must exist")

        cases = {
            c.id: c
            for c in await self.list_cases(workspace_id, base_run.dataset_id)
        }
        base_by_case = {r.case_id: r for r in base_results}
        cand_by_case = {r.case_id: r for r in cand_results}

        deltas: list[dict] = []
        slice_stats: dict[str, dict[str, int]] = {}
        for case_id, b_res in base_by_case.items():
            c_res = cand_by_case.get(case_id)
            if c_res is None:
                continue
            slice_name = (
                cases[case_id].slice_name if case_id in cases else None
            ) or "default"
            s = slice_stats.setdefault(
                slice_name, {"total": 0, "base_pass": 0, "cand_pass": 0}
            )
            s["total"] += 1
            s["base_pass"] += int(b_res.passed)
            s["cand_pass"] += int(c_res.passed)
            deltas.append(
                {
                    "case_id": str(case_id),
                    "slice": slice_name,
                    "baseline_passed": b_res.passed,
                    "candidate_passed": c_res.passed,
                    "recall_delta": round(
                        (c_res.recall_at_k or 0.0) - (b_res.recall_at_k or 0.0), 4
                    ),
                    "faithfulness_delta": round(
                        (c_res.faithfulness or 0.0) - (b_res.faithfulness or 0.0), 4
                    ),
                }
            )

        base_pass_rate = (
            sum(1 for r in base_results if r.passed) / len(base_results)
            if base_results
            else 0.0
        )
        cand_pass_rate = (
            sum(1 for r in cand_results if r.passed) / len(cand_results)
            if cand_results
            else 0.0
        )
        gate_failures: list[str] = []
        if (cand_run.recall_at_k or 0.0) < min_recall:
            gate_failures.append("min_recall")
        if (cand_run.faithfulness or 0.0) < min_faithfulness:
            gate_failures.append("min_faithfulness")
        if (base_pass_rate - cand_pass_rate) > max_pass_rate_drop:
            gate_failures.append("max_pass_rate_drop")

        return {
            "baseline_run_id": str(baseline_run_id),
            "candidate_run_id": str(candidate_run_id),
            "baseline_pass_rate": round(base_pass_rate, 4),
            "candidate_pass_rate": round(cand_pass_rate, 4),
            "slices": slice_stats,
            "cases": deltas,
            "release_gate_passed": len(gate_failures) == 0,
            "gate_failures": gate_failures,
        }

    async def get_online_policy(
        self, workspace_id: uuid.UUID
    ) -> OnlineEvalPolicy | None:
        return await online.get_online_policy(self._session, workspace_id)

    async def upsert_online_policy(
        self,
        workspace_id: uuid.UUID,
        *,
        enabled: bool,
        sample_rate: float,
        idle_seconds: int,
        daily_budget_usd: float,
    ) -> OnlineEvalPolicy:
        return await online.upsert_online_policy(
            self._session,
            workspace_id,
            enabled=enabled,
            sample_rate=sample_rate,
            idle_seconds=idle_seconds,
            daily_budget_usd=daily_budget_usd,
        )

    async def record_online_sample(
        self,
        workspace_id: uuid.UUID,
        *,
        execution_run_id: uuid.UUID | None,
        conversation_id: uuid.UUID | None,
        question: str,
        answer: str,
        judge_score: float | None = None,
        judge_version: str = "v1",
    ) -> OnlineEvalSample | None:
        return await online.record_online_sample(
            self._session,
            workspace_id,
            execution_run_id=execution_run_id,
            conversation_id=conversation_id,
            question=question,
            answer=answer,
            judge_score=judge_score,
            judge_version=judge_version,
        )

    async def annotate_sample(
        self,
        workspace_id: uuid.UUID,
        sample_id: uuid.UUID,
        *,
        actor_user_id: uuid.UUID,
        human_label: str,
        human_score: float,
    ) -> OnlineEvalSample | None:
        return await online.annotate_sample(
            self._session,
            workspace_id,
            sample_id,
            actor_user_id=actor_user_id,
            human_label=human_label,
            human_score=human_score,
        )

    async def promote_sample_to_case(
        self,
        workspace_id: uuid.UUID,
        sample_id: uuid.UUID,
        dataset_id: uuid.UUID,
        *,
        question: str,
        expected_answer: str | None = None,
    ) -> EvalCase | None:
        return await online.promote_sample_to_case(
            self._session,
            workspace_id,
            sample_id,
            dataset_id,
            question=question,
            expected_answer=expected_answer,
        )

    async def judge_calibration(self, workspace_id: uuid.UUID) -> dict:
        return await online.judge_calibration(self._session, workspace_id)
