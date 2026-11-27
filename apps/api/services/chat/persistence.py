"""Chat turn persistence, memory outbox enqueue, and usage-event recording."""

from __future__ import annotations

import uuid

from providers.llm.types import Usage
from services.accounting import AccountingService
from services.chat.context import model_name
from services.conversations import ConversationService
from workers.tokenization import count_tokens


async def record_usage_event(
    session,
    *,
    event_key: str,
    operation: str,
    outcome: str,
    workspace_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    run_id: uuid.UUID,
    provider: str | None,
    model: str | None,
    usage: Usage | None,
    prompt_text: str = "",
    output_text: str = "",
    latency_ms: int | None = None,
    provenance: str = "live",
) -> None:
    """Record a measured, estimated, or unknown ``UsageEvent`` for a chat run."""
    if usage is not None:
        unit_status = "measured"
        input_tokens: int | None = usage.input_tokens
        output_tokens: int | None = usage.output_tokens
    elif prompt_text or output_text:
        unit_status = "estimated"
        input_tokens = count_tokens(prompt_text) if prompt_text else None
        output_tokens = count_tokens(output_text) if output_text else None
    else:
        unit_status = "unknown"
        input_tokens = None
        output_tokens = None
    await AccountingService(session).record_usage_event(
        event_key=event_key,
        operation=operation,
        outcome=outcome,
        unit_status=unit_status,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        run_id=run_id,
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
        provenance=provenance,
    )


async def persist_turn(
    session,
    conversations: ConversationService,
    conversation,
    query: str,
    answer: str,
    provider_name: str,
    citations: list,
    usage,
    latency: int,
    new_title: str | None,
    prompt_text: str = "",
    answerable: bool | None = None,
    model: str | None = None,
    confidence_score: float | None = None,
    confidence_level: str | None = None,
    confidence_breakdown: dict | None = None,
    retrieval_diagnostics: dict | None = None,
) -> None:
    """Persist user + assistant messages, update title, and enqueue memory outbox."""
    resolved_model = model or model_name(provider_name)
    tokens_estimated = usage is None
    input_tokens = usage.input_tokens if usage else count_tokens(prompt_text)
    output_tokens = usage.output_tokens if usage else count_tokens(answer)
    await conversations.add_message(
        conversation.id, role="user", content=query, commit=False
    )
    asst_msg = await conversations.add_message(
        conversation.id,
        role="assistant",
        content=answer,
        citations=[
            {
                **item.model_dump(),
                "chunk_id": str(item.chunk_id),
                "document_id": str(item.document_id),
            }
            for item in citations
        ],
        provider=provider_name,
        model=resolved_model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency,
        tokens_estimated=tokens_estimated,
        answerable=answerable,
        confidence_score=confidence_score,
        confidence_level=confidence_level,
        confidence_breakdown=confidence_breakdown,
        retrieval_diagnostics=retrieval_diagnostics,
    )
    if new_title:
        conversation.title = new_title
    if session is not None and answerable:
        try:
            from services.memory import MemoryService, contains_secret

            if not contains_secret(query):
                await MemoryService(session).enqueue_outbox(
                    workspace_id=conversation.workspace_id,
                    actor_user_id=conversation.user_id,
                    project_id=getattr(conversation, "project_id", None),
                    conversation_id=conversation.id,
                    idempotency_key=f"turn:{conversation.id}:{asst_msg.id}",
                    source_type="chat_turn",
                    payload={
                        "user_text": query[:1500],
                        "assistant_text": answer[:1500],
                    },
                )
        except Exception:
            pass
    await conversations.commit()
