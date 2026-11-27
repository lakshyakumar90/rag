"""From-scratch RAG eval engine: retrieval metrics + LLM-as-a-Judge."""

from services.evals.judge import (
    evaluate_answer_relevancy,
    evaluate_citation_accuracy,
    evaluate_faithfulness,
)
from services.evals.metrics import (
    JudgeMetricResult,
    compute_mrr,
    compute_ndcg_at_k,
    compute_recall_at_k,
)
from services.evals.service import EvalService

__all__ = [
    "EvalService",
    "JudgeMetricResult",
    "compute_mrr",
    "compute_ndcg_at_k",
    "compute_recall_at_k",
    "evaluate_answer_relevancy",
    "evaluate_citation_accuracy",
    "evaluate_faithfulness",
]
