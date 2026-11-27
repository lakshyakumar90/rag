"""LLM-as-a-Judge evaluation metrics with deterministic lexical fallbacks."""

from __future__ import annotations

import logging
import re

from providers.llm.base import LLMProvider
from providers.llm.types import ChatMessage
from services.evals.metrics import (
    JudgeMetricResult,
    clamp01,
    extract_json_object,
    token_overlap,
)

logger = logging.getLogger(__name__)

_CITATION_RE = re.compile(r"\[(\d{1,3})\]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


async def evaluate_faithfulness(
    answer: str, context: str, judge_llm: LLMProvider | None = None
) -> JudgeMetricResult:
    """Extract atomic claims from answer and check SUPPORTED vs UNSUPPORTED."""
    if not answer.strip() or answer.strip().lower() == "i don't know":
        return JudgeMetricResult(
            score=1.0,
            reasoning="Abstention or empty answer makes no unsupported claims.",
            details={"claims": []},
        )

    if judge_llm is not None:
        prompt = (
            "You are a strict RAG faithfulness judge.\n"
            "1. Decompose the ANSWER into atomic factual claims.\n"
            "2. For each claim, classify it as SUPPORTED or UNSUPPORTED based ONLY "
            "on CONTEXT.\n"
            "Return STRICT JSON ONLY with keys: "
            '{"claims": [{"claim": "...", "verdict": "SUPPORTED"|"UNSUPPORTED", '
            '"reason": "..."}], "reasoning": "..."}.\n\n'
            f"<context>\n{context[:4000]}\n</context>\n\n"
            f"<answer>\n{answer[:2000]}\n</answer>"
        )
        try:
            resp = await judge_llm.complete(
                [ChatMessage(role="user", content=prompt)],
                max_tokens=512,
                temperature=0.0,
            )
            data = extract_json_object(resp.text)
            claims = data.get("claims") or []
            if claims:
                supported = sum(
                    1
                    for c in claims
                    if str(c.get("verdict", "")).upper() == "SUPPORTED"
                )
                score = clamp01(supported / len(claims))
                return JudgeMetricResult(
                    score=score,
                    reasoning=str(data.get("reasoning") or ""),
                    details={
                        "claims": claims,
                        "supported": supported,
                        "total": len(claims),
                    },
                )
        except Exception as exc:
            logger.warning("Faithfulness judge LLM fallback: %s", exc)

    sentences = [
        s.strip() for s in _SENTENCE_SPLIT_RE.split(answer.strip()) if s.strip()
    ]
    claims = []
    supported = 0
    for sentence in sentences:
        overlap = token_overlap(sentence, context)
        verdict = "SUPPORTED" if overlap >= 0.35 else "UNSUPPORTED"
        if verdict == "SUPPORTED":
            supported += 1
        claims.append(
            {"claim": sentence, "verdict": verdict, "overlap": round(overlap, 3)}
        )
    score = clamp01(supported / max(1, len(claims)))
    return JudgeMetricResult(
        score=score,
        reasoning="Lexical claim support ratio against retrieved context.",
        details={"claims": claims, "supported": supported, "total": len(claims)},
    )


async def evaluate_answer_relevancy(
    query: str, answer: str, judge_llm: LLMProvider | None = None
) -> JudgeMetricResult:
    """Score 0.0-1.0 on whether the answer directly addresses the query."""
    if not answer.strip():
        return JudgeMetricResult(score=0.0, reasoning="Empty answer.", details={})

    if judge_llm is not None:
        prompt = (
            "You are a strict RAG answer relevancy judge.\n"
            "Score from 0.0 to 1.0 whether ANSWER directly and completely addresses "
            "QUERY.\n"
            'Return STRICT JSON ONLY: {"score": 0.0, "reasoning": "..."}.\n\n'
            f"QUERY: {query}\n\nANSWER: {answer[:2000]}"
        )
        try:
            resp = await judge_llm.complete(
                [ChatMessage(role="user", content=prompt)],
                max_tokens=256,
                temperature=0.0,
            )
            data = extract_json_object(resp.text)
            return JudgeMetricResult(
                score=clamp01(float(data["score"])),
                reasoning=str(data.get("reasoning") or ""),
                details=data,
            )
        except Exception as exc:
            logger.warning("Relevancy judge LLM fallback: %s", exc)

    overlap = token_overlap(query, answer)
    return JudgeMetricResult(
        score=clamp01(0.4 + 0.6 * overlap if overlap > 0 else 0.1),
        reasoning="Lexical query-to-answer relevancy heuristic.",
        details={"token_overlap": round(overlap, 3)},
    )


async def evaluate_citation_accuracy(
    answer: str,
    sources: dict[int, str],
    judge_llm: LLMProvider | None = None,
) -> JudgeMetricResult:
    """Verify every [n] marker maps to a valid chunk supporting the citing sentence."""
    sentences = [
        s.strip() for s in _SENTENCE_SPLIT_RE.split(answer.strip()) if s.strip()
    ]
    cited_pairs: list[tuple[str, int]] = []
    for sentence in sentences:
        for match in _CITATION_RE.finditer(sentence):
            cited_pairs.append((sentence, int(match.group(1))))

    if not cited_pairs:
        if answer.strip().lower() == "i don't know":
            return JudgeMetricResult(
                score=1.0,
                reasoning="Abstention requires no citations.",
                details={"checks": []},
            )
        return JudgeMetricResult(
            score=0.0,
            reasoning="Substantive answer contains no [n] citations.",
            details={"checks": []},
        )

    if judge_llm is not None:
        source_block = "\n".join(
            f"[{num}]: {text[:500]}" for num, text in sorted(sources.items())
        )
        prompt = (
            "You are a strict citation verification judge.\n"
            "For each [n] citation in ANSWER, verify whether source [n] exists and "
            "actually supports the sentence citing it.\n"
            'Return STRICT JSON ONLY: {"checks": [{"citation": 1, "valid": true, '
            '"reason": "..."}], "score": 0.0, "reasoning": "..."}.\n\n'
            f"SOURCES:\n{source_block}\n\nANSWER:\n{answer[:2000]}"
        )
        try:
            resp = await judge_llm.complete(
                [ChatMessage(role="user", content=prompt)],
                max_tokens=512,
                temperature=0.0,
            )
            data = extract_json_object(resp.text)
            checks = data.get("checks") or []
            if "score" in data:
                score = clamp01(float(data["score"]))
            elif checks:
                valid_count = sum(1 for c in checks if bool(c.get("valid")))
                score = clamp01(valid_count / len(checks))
            else:
                score = 0.0
            return JudgeMetricResult(
                score=score,
                reasoning=str(data.get("reasoning") or ""),
                details={"checks": checks},
            )
        except Exception as exc:
            logger.warning("Citation accuracy judge LLM fallback: %s", exc)

    checks = []
    valid = 0
    for sentence, num in cited_pairs:
        source_text = sources.get(num)
        if source_text is None:
            checks.append(
                {"citation": num, "valid": False, "reason": "Missing source id"}
            )
            continue
        overlap = token_overlap(sentence, source_text)
        is_valid = overlap >= 0.2
        if is_valid:
            valid += 1
        checks.append(
            {
                "citation": num,
                "valid": is_valid,
                "overlap": round(overlap, 3),
            }
        )
    return JudgeMetricResult(
        score=clamp01(valid / len(cited_pairs)),
        reasoning="Verified [n] markers against mapped source chunks.",
        details={"checks": checks, "valid": valid, "total": len(cited_pairs)},
    )
