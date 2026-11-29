"""Shared prompt-assembly, scoping, citation, and diagnostics helpers for chat."""

from __future__ import annotations

import inspect
import uuid

from core.config import get_settings
from core.prompting import SYSTEM_PROMPT, build_memory_block, parse_citations
from providers.llm.types import ChatMessage
from schemas import Citation, SourceRef
from services.conversations import ConversationService
from services.retrieval import RetrievalService
from services.workspaces import WorkspaceContext


def model_options(provider: object, method: str, model: str | None) -> dict[str, str]:
    """Pass ``model`` only to adapters that accept it (test doubles often don't)."""
    if not model:
        return {}
    function = getattr(provider, method, None)
    if function is None:
        return {}
    parameters = inspect.signature(function).parameters.values()
    if any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD or parameter.name == "model"
        for parameter in parameters
    ):
        return {"model": model}
    return {}


def model_name(provider_name: str) -> str | None:
    """Resolve default configured model name for a provider identifier."""
    settings = get_settings()
    if provider_name in ("openai", "openai-compatible"):
        return settings.openai_model
    if provider_name == "anthropic":
        return settings.anthropic_model
    if provider_name == "ollama":
        return settings.ollama_llm_model
    if provider_name == "cli-codex":
        return settings.cli_codex_model
    if provider_name == "cli-opencode":
        return settings.cli_opencode_model or provider_name
    if provider_name.startswith("cli-"):
        return provider_name
    return None


async def load_memory_block(
    retrieval: RetrievalService,
    context: WorkspaceContext,
    *,
    query_text: str | None = None,
    project_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    memory_enabled: bool = True,
) -> tuple[str, list[str]]:
    """Load authorized, valid memories + procedural rules into ``<memory>``."""
    if not memory_enabled:
        return "", []
    session = getattr(retrieval, "_session", None)
    if session is None:
        return "", []
    try:
        from services.memory import MemoryService

        query_vector: list[float] | None = None
        embeddings = getattr(retrieval, "_embeddings", None)
        if embeddings is not None and query_text:
            try:
                query_vector = await embeddings.embed_query(query_text)
            except Exception:
                query_vector = None

        memories, rules = await MemoryService(session).retrieve_for_prompt(
            context.workspace.id,
            query_vector=query_vector,
            top_k=5,
            user_id=context.user.id,
            project_id=project_id,
            session_id=session_id,
            query_text=query_text,
            memory_enabled=memory_enabled,
        )
        used_ids = [str(m.id) for m in [*memories, *rules]]
        return build_memory_block(memories, rules), used_ids
    except Exception:
        return "", []


async def load_project_scope(
    session,
    context: WorkspaceContext,
    project_id: uuid.UUID | None,
    document_ids: list[uuid.UUID] | None,
) -> tuple[list[uuid.UUID] | None, str]:
    """Return ``(scoped_document_ids, approved_project_context_block)``."""
    if project_id is None or session is None:
        return document_ids, ""
    from services.projects import ProjectService

    proj_svc = ProjectService(session)
    scoped_docs = await proj_svc.visible_project_document_ids(
        context, project_id, document_ids
    )
    # Never fall back to workspace-wide search when a project has zero visible docs.
    effective_docs = scoped_docs if scoped_docs else [uuid.UUID(int=0)]
    project_block = await proj_svc.build_approved_context_block(context, project_id)
    return effective_docs, project_block


def build_chat_messages(
    *,
    effective_query: str,
    context_text: str,
    conversations: ConversationService | None,
    conversation,
    history: list,
    project_block: str,
    memory_block: str,
) -> list[ChatMessage]:
    """Build system + truncated history + grounded user prompt messages."""
    sys_prompt = SYSTEM_PROMPT
    if project_block:
        sys_prompt = f"{sys_prompt}\n\n{project_block}"
    if memory_block:
        sys_prompt = f"{sys_prompt}\n\n{memory_block}"
    messages = [ChatMessage(role="system", content=sys_prompt)]
    if conversation is not None and conversations is not None:
        filtered_history = []
        for item in conversations.truncate_history(history):
            if item.role not in ("user", "assistant"):
                continue
            if (
                item.role == "assistant"
                and item.content.strip().lower() == "i don't know"
            ):
                if filtered_history and filtered_history[-1].role == "user":
                    filtered_history.pop()
                continue
            filtered_history.append(item)
        for item in filtered_history:
            messages.append(ChatMessage(role=item.role, content=item.content))
    messages.append(
        ChatMessage(
            role="user",
            content=f"Question: {effective_query}\n\n{context_text}",
        )
    )
    return messages


def build_diagnostics(
    effective_query: str, search, used_memory_ids: list[str] | None = None
) -> dict:
    """Build structured retrieval diagnostics payload for inspection and storage."""
    return {
        "rewritten_query": effective_query,
        "retrieval_ms": search.retrieval_ms,
        "reranked": search.reranked,
        "cache_hit": search.cache_hit,
        "used_memory_ids": used_memory_ids or [],
        "chunks": [
            {
                "chunk_id": str(item.chunk_id),
                "filename": item.filename,
                "page_number": item.page_number,
                "dense_rank": item.dense_rank,
                "lexical_rank": item.lexical_rank,
                "rrf_score": item.rrf_score,
                "rerank_score": item.rerank_score,
                "score": item.score,
            }
            for item in search.items
        ],
    }


def build_citations(answer_text: str, built_sources: list) -> list[Citation]:
    """Parse ``[n]`` citation markers into ``Citation`` schemas."""
    return [
        Citation(
            number=citation.number,
            chunk_id=citation.chunk_id,
            document_id=citation.document_id,
            filename=citation.filename,
            page_number=citation.page_number,
            heading_path=citation.heading_path,
        )
        for citation in parse_citations(answer_text, built_sources)
    ]


def source_ref(item, number: int) -> SourceRef:
    """Map a retrieved chunk item to a numbered ``SourceRef``."""
    return SourceRef(
        number=number,
        chunk_id=item.chunk_id,
        document_id=item.document_id,
        filename=item.filename,
        page_number=item.page_number,
        heading_path=item.heading_path,
        excerpt=getattr(item, "text", None),
        char_start=getattr(item, "char_start", None),
        char_end=getattr(item, "char_end", None),
        dense_rank=getattr(item, "dense_rank", None),
        lexical_rank=getattr(item, "lexical_rank", None),
        rrf_score=getattr(item, "rrf_score", None),
        rerank_score=getattr(item, "rerank_score", None),
    )
