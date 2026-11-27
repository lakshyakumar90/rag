"""Pure-Python retrieval metrics and shared scoring helpers for RAG evals."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{3,}")


def compute_recall_at_k(
    retrieved_ids: list[str], expected_ids: list[str], k: int
) -> float:
    """Fraction of expected IDs recovered within the top-k retrieved IDs."""
    if not expected_ids:
        return 1.0
    if k <= 0 or not retrieved_ids:
        return 0.0
    expected = set(expected_ids)
    top_k = set(retrieved_ids[:k])
    return round(len(expected & top_k) / len(expected), 4)


def compute_mrr(retrieved_ids: list[str], expected_ids: list[str]) -> float:
    """Mean Reciprocal Rank (1/rank of the first relevant hit, or 0.0)."""
    if not expected_ids:
        return 1.0
    expected = set(expected_ids)
    for rank, item in enumerate(retrieved_ids, start=1):
        if item in expected:
            return round(1.0 / rank, 4)
    return 0.0


def compute_ndcg_at_k(
    retrieved_ids: list[str], expected_ids: list[str], k: int
) -> float:
    """Normalized Discounted Cumulative Gain @ K (binary relevance)."""
    if not expected_ids:
        return 1.0
    if k <= 0 or not retrieved_ids:
        return 0.0
    expected = set(expected_ids)
    dcg = 0.0
    seen: set[str] = set()
    for rank, item in enumerate(retrieved_ids[:k], start=1):
        if item in expected and item not in seen:
            seen.add(item)
            dcg += 1.0 / math.log2(rank + 1)
    ideal_hits = min(len(expected), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    if idcg == 0.0:
        return 0.0
    return round(dcg / idcg, 4)


@dataclass(frozen=True)
class JudgeMetricResult:
    score: float
    reasoning: str
    details: dict


def extract_json_object(raw: str) -> dict:
    """Parse strict JSON from an LLM judge response (tolerates ```json fences)."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Judge output must be a JSON object")
    return data


def clamp01(value: float) -> float:
    """Clamp a numeric score into ``[0.0, 1.0]`` rounded to 4 decimals."""
    return round(max(0.0, min(1.0, float(value))), 4)


def token_overlap(left: str, right: str) -> float:
    """Directional token overlap ratio from ``left`` into ``right``."""
    left_tokens = {tok for tok in _TOKEN_RE.findall(left.lower())}
    right_tokens = {tok for tok in _TOKEN_RE.findall(right.lower())}
    if not left_tokens:
        return 1.0
    return len(left_tokens & right_tokens) / len(left_tokens)
