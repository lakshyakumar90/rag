"""Grounded RAG answering with optional conversation history."""

import asyncio
import inspect
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

from core.config import get_settings
from core.prompting import (
    SYSTEM_PROMPT,
    build_context,
    build_memory_block,
    parse_citations,
)
from providers.llm.base import LLMProvider
from providers.llm.registry import create_llm_provider
from providers.llm.types import ChatMessage, Error, TextDelta, Usage
from schemas import ChatResponse, Citation, SourceRef
from services.accounting import AccountingService
from services.ai_settings import AISettingsService
from services.confidence import compute_answer_confidence
from services.conversations import ConversationService
from services.execution import (
    ExecutionPolicy,
    ExecutionService,
    classify_error,
    current_run_id,
)
from services.retrieval import RetrievalService
from services.workspaces import WorkspaceContext
from workers.tokenization import count_tokens

CANCEL_CHANNEL_PREFIX = "chat:cancel:"

# Local task map paired with Redis Pub/Sub so cancellation works across replicas.
active_streams: dict[uuid.UUID, asyncio.Task] = {}


def cancel_stream(conversation_id: uuid.UUID) -> bool:
    """Cancel an in-flight stream in this process; False if none is active."""
    task = active_streams.get(conversation_id)
    if task is None or task.done():
        return False
    task.cancel()
    return True


async def publish_cancel_stream(stream_id: uuid.UUID, redis_client=None) -> bool:
    """Publish a cancellation signal on Redis `chat:cancel:<stream_id>`."""
    local_cancelled = cancel_stream(stream_id)
    redis = redis_client
    if redis is None:
        try:
            from core.redis import get_redis_client

            redis = get_redis_client()
        except Exception:
            redis = None
    if redis is not None:
        try:
            receivers = await redis.publish(
                f"{CANCEL_CHANNEL_PREFIX}{stream_id}", "cancel"
            )
            return local_cancelled or bool(receivers)
        except Exception:
            pass
    return local_cancelled


async def watch_redis_cancel(
    stream_id: uuid.UUID, task: asyncio.Task, redis_client
) -> None:
    """Subscribe to `chat:cancel:<stream_id>` and cancel the local stream task."""
    channel = f"{CANCEL_CHANNEL_PREFIX}{stream_id}"
    pubsub = redis_client.pubsub()
    try:
        await pubsub.subscribe(channel)
        async for message in pubsub.listen():
            if message and message.get("type") == "message":
                if not task.done():
                    task.cancel()
                break
    except asyncio.CancelledError:
        return
    except Exception:
        return
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception:
            pass


def _model_options(provider: object, method: str, model: str | None) -> dict[str, str]:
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


def _model_name(provider_name: str) -> str | None:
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


class ChatService:
    def __init__(
        self,
        retrieval: RetrievalService,
        conversations: ConversationService | None = None,
        defaults: AISettingsService | None = None,
    ) -> None:
        self._retrieval = retrieval
        self._conversations = conversations
        self._defaults = defaults

    async def _record_usage_event(
        self,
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

    async def _memory_block(
        self,
        context: WorkspaceContext,
        *,
        query_text: str | None = None,
        project_id: uuid.UUID | None = None,
        session_id: uuid.UUID | None = None,
        memory_enabled: bool = True,
    ) -> tuple[str, list[str]]:
        """Load authorized, valid memories + procedural rules into <memory>."""
        if not memory_enabled:
            return "", []
        session = getattr(self._retrieval, "_session", None)
        if session is None:
            return "", []
        try:
            from services.memory import MemoryService

            query_vector: list[float] | None = None
            embeddings = getattr(self._retrieval, "_embeddings", None)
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

    async def _create_provider(self, context: WorkspaceContext, name: str):
        if name.startswith("config:") and self._defaults is not None:
            return await self._defaults.provider_for(context.user.id, name)
        return create_llm_provider(name)

    async def _selection(
        self,
        context: WorkspaceContext,
        provider_name: str | None,
        model: str | None,
        conversation,
    ) -> tuple[str, str | None]:
        """Resolve provider/model: explicit > conversation > Settings > server."""
        settings = get_settings()
        if not provider_name and conversation is not None:
            provider_name = getattr(conversation, "provider", None)
            model = model or getattr(conversation, "model", None)
        if not provider_name and self._defaults is not None:
            defaults = await self._defaults.get_defaults(context.user.id)
            provider_name = defaults.provider
            model = model or defaults.model
        provider_name = (
            provider_name or settings.chat_default_provider or settings.llm_provider
        )
        return provider_name, model or _model_name(provider_name)

    async def _project_scope(
        self,
        session,
        context: WorkspaceContext,
        project_id: uuid.UUID | None,
        document_ids: list[uuid.UUID] | None,
    ) -> tuple[list[uuid.UUID] | None, str]:
        if project_id is None or session is None:
            return document_ids, ""
        from services.projects import ProjectService

        proj_svc = ProjectService(session)
        scoped_docs = await proj_svc.visible_project_document_ids(
            context, project_id, document_ids
        )
        # Never fall back to workspace-wide search when a project has zero visible docs.
        effective_docs = scoped_docs if scoped_docs else [uuid.UUID(int=0)]
        project_block = await proj_svc.build_approved_context_block(
            context, project_id
        )
        return effective_docs, project_block

    async def answer(
        self,
        context: WorkspaceContext,
        query: str,
        top_k: int | None = None,
        document_ids: list[uuid.UUID] | None = None,
        provider_name: str | None = None,
        conversation_id: uuid.UUID | None = None,
        model: str | None = None,
        project_id: uuid.UUID | None = None,
        memory_enabled: bool = True,
        policy: ExecutionPolicy | None = None,
        llm_override: LLMProvider | None = None,
    ) -> ChatResponse:
        settings = get_settings()

        conversation = None
        history = []
        conversations = self._conversations
        if conversation_id is not None:
            if conversations is None:
                raise RuntimeError("conversation support is not configured")
            conversation = await conversations.get(context, conversation_id)
            history = await conversations.messages(context, conversation_id)

        provider_name, model = await self._selection(
            context, provider_name, model, conversation
        )

        session = getattr(self._retrieval, "_session", None)
        effective_project_id = project_id or (
            getattr(conversation, "project_id", None)
            if conversation is not None
            else None
        )
        scoped_document_ids, project_block = await self._project_scope(
            session, context, effective_project_id, document_ids
        )
        if (
            conversation is not None
            and effective_project_id is not None
            and getattr(conversation, "project_id", None) is None
        ):
            conversation.project_id = effective_project_id
        exec_svc = ExecutionService(session) if session is not None else None
        run = (
            await exec_svc.start_run(
                operation="chat.complete",
                workspace_id=context.workspace.id,
                actor_user_id=context.user.id,
                project_id=effective_project_id,
                conversation_id=conversation_id,
                provider=provider_name,
                model=model,
            )
            if exec_svc is not None
            else None
        )
        run_token = current_run_id.set(run.id) if run is not None else None
        active_policy = policy or ExecutionPolicy()
        provider: LLMProvider | None = llm_override
        try:
            if conversation is not None:
                assert conversations is not None
                provider = await self._create_provider(context, provider_name)
                # Follow-ups ("what about the second one?") need a standalone query.
                if exec_svc is not None and run is not None:
                    async with exec_svc.span(
                        run_id=run.id,
                        operation="rewrite",
                        provider=provider_name,
                        model=model,
                    ):
                        effective_query = await conversations.rewrite_query(
                            history, query, provider
                        )
                else:
                    effective_query = await conversations.rewrite_query(
                        history, query, provider
                    )
            else:
                effective_query = query

            if exec_svc is not None and run is not None:
                async with exec_svc.span(run_id=run.id, operation="retrieve"):
                    search = await self._retrieval.search(
                        context,
                        effective_query,
                        top_k=top_k,
                        document_ids=scoped_document_ids,
                    )
            else:
                search = await self._retrieval.search(
                    context,
                    effective_query,
                    top_k=top_k,
                    document_ids=scoped_document_ids,
                )
            sources_refs = [
                self._source_ref(item, number)
                for number, item in enumerate(search.items, start=1)
            ]
            if not search.answerable or not search.items:
                answer_text = "I don't know"
                citations: list = []
                sources = sources_refs
                usage = None
                latency = 0
                used_memory_ids: list[str] = []
            else:
                built = build_context(
                    search.items, settings.prompt_context_token_budget
                )
                if not built.sources:
                    answer_text = "I don't know"
                    citations, sources, usage, latency = [], sources_refs, None, 0
                    used_memory_ids = []
                else:
                    if exec_svc is not None and run is not None:
                        async with exec_svc.span(
                            run_id=run.id, operation="memory.retrieve"
                        ):
                            memory_block, used_memory_ids = await self._memory_block(
                                context,
                                query_text=effective_query,
                                project_id=effective_project_id,
                                session_id=conversation_id,
                                memory_enabled=memory_enabled,
                            )
                    else:
                        memory_block, used_memory_ids = await self._memory_block(
                            context,
                            query_text=effective_query,
                            project_id=effective_project_id,
                            session_id=conversation_id,
                            memory_enabled=memory_enabled,
                        )
                    sys_prompt = SYSTEM_PROMPT
                    if project_block:
                        sys_prompt = f"{sys_prompt}\n\n{project_block}"
                    if memory_block:
                        sys_prompt = f"{sys_prompt}\n\n{memory_block}"
                    messages = [ChatMessage(role="system", content=sys_prompt)]
                    if conversation is not None:
                        assert conversations is not None
                        for item in conversations.truncate_history(history):
                            if item.role in ("user", "assistant"):
                                messages.append(
                                    ChatMessage(role=item.role, content=item.content)
                                )
                    messages.append(
                        ChatMessage(
                            role="user",
                            content=f"Question: {effective_query}\n\n{built.text}",
                        )
                    )
                    if provider is None:
                        provider = llm_override or await self._create_provider(
                            context, provider_name
                        )
                    started = time.monotonic()
                    prompt_text = "\n".join(message.content for message in messages)
                    gen_outcome = "succeeded"
                    completion = None
                    try:
                        if exec_svc is not None and run is not None:
                            async with exec_svc.span(
                                run_id=run.id,
                                operation="generate",
                                provider=provider_name,
                                model=model,
                            ):
                                completion = await provider.complete(
                                    messages,
                                    max_tokens=settings.chat_max_tokens,
                                    **_model_options(provider, "complete", model),
                                )
                        else:
                            completion = await provider.complete(
                                messages,
                                max_tokens=settings.chat_max_tokens,
                                **_model_options(provider, "complete", model),
                            )
                    except asyncio.CancelledError:
                        gen_outcome = "cancelled"
                        raise
                    except Exception:
                        gen_outcome = "failed"
                        raise
                    finally:
                        latency = int((time.monotonic() - started) * 1000)
                        if session is not None and run is not None:
                            await self._record_usage_event(
                                session,
                                event_key=f"run:{run.id}:generate:1",
                                operation="generate",
                                outcome=gen_outcome,
                                workspace_id=context.workspace.id,
                                actor_user_id=context.user.id,
                                run_id=run.id,
                                provider=provider_name,
                                model=model,
                                usage=completion.usage if completion else None,
                                prompt_text=(
                                    prompt_text if gen_outcome == "succeeded" else ""
                                ),
                                output_text=(
                                    completion.text if completion else ""
                                ),
                                latency_ms=latency,
                                provenance="live",
                            )
                    answer_text = completion.text
                    usage = completion.usage
                    sources = [
                        SourceRef(
                            number=source.number,
                            chunk_id=source.chunk_id,
                            document_id=source.document_id,
                            filename=source.filename,
                            page_number=source.page_number,
                            heading_path=source.heading_path,
                        )
                        for source in built.sources
                    ]
                    citations = [
                        Citation(
                            number=citation.number,
                            chunk_id=citation.chunk_id,
                            document_id=citation.document_id,
                            filename=citation.filename,
                            page_number=citation.page_number,
                            heading_path=citation.heading_path,
                        )
                        for citation in parse_citations(answer_text, built.sources)
                    ]

            new_title: str | None = None
            if (
                conversation is not None
                and conversations is not None
                and provider is not None
                and not history
                and conversation.title == "New conversation"
            ):
                new_title = await conversations.generate_title(query, provider)

            is_answerable = answer_text != "I don't know"
            confidence = await compute_answer_confidence(
                answer=answer_text,
                answerable=is_answerable,
                search_items=search.items,
                valid_source_numbers={s.number for s in sources},
            )
            diagnostics = {
                "rewritten_query": effective_query,
                "retrieval_ms": search.retrieval_ms,
                "reranked": search.reranked,
                "cache_hit": search.cache_hit,
                "used_memory_ids": [],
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
            if (
                active_policy.persist_conversation
                and conversation is not None
                and conversations is not None
            ):
                await self._persist(
                    conversations,
                    conversation,
                    query,
                    answer_text,
                    provider_name,
                    citations,
                    usage,
                    latency,
                    new_title,
                    answerable=is_answerable,
                    model=model,
                    confidence_score=confidence.score,
                    confidence_level=confidence.level,
                    confidence_breakdown=confidence.breakdown,
                    retrieval_diagnostics=diagnostics,
                )
            if exec_svc is not None and run is not None:
                await exec_svc.finish_run(
                    run,
                    status="succeeded",
                    diagnostics={
                        "answerable": is_answerable,
                        "cache_hit": search.cache_hit,
                        "reranked": search.reranked,
                        "source_count": len(sources),
                    },
                )
                if conversation is None and hasattr(session, "commit"):
                    await session.commit()

            return ChatResponse(
                answer=answer_text,
                answerable=is_answerable,
                provider=provider_name,
                model=model,
                citations=citations,
                sources=sources,
                conversation_id=conversation_id,
                confidence_score=confidence.score,
                confidence_level=confidence.level,
                confidence_breakdown=confidence.breakdown,
                retrieval_diagnostics=diagnostics,
                run_id=run.id if run is not None else None,
            )
        except Exception as exc:
            if exec_svc is not None and run is not None:
                await exec_svc.finish_run(
                    run,
                    status="failed",
                    error_category=classify_error(exc),
                    diagnostics={"error_type": type(exc).__name__},
                )
                if hasattr(session, "commit"):
                    await session.commit()
            raise
        finally:
            if run_token is not None:
                current_run_id.reset(run_token)
            if provider is not None and provider is not llm_override:
                close = getattr(provider, "close", None)
                if close:
                    await close()

    async def _persist(
        self,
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
        model = model or _model_name(provider_name)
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
            model=model,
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
        session = getattr(self._retrieval, "_session", None)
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

    async def stream_answer(
        self,
        context: WorkspaceContext,
        query: str,
        top_k: int | None = None,
        document_ids: list[uuid.UUID] | None = None,
        provider_name: str | None = None,
        conversation_id: uuid.UUID | None = None,
        is_disconnected: Callable[[], Awaitable[bool]] | None = None,
        model: str | None = None,
        project_id: uuid.UUID | None = None,
        memory_enabled: bool = True,
    ) -> AsyncIterator[dict]:
        """Yield normalized SSE events, persisting the answer even on disconnect."""
        settings = get_settings()
        conversations = self._conversations
        conversation = None
        history: list = []
        provider: LLMProvider | None = None
        collected: list[str] = []
        citations: list[Citation] = []
        sources: list[SourceRef] = []
        usage: Usage | None = None
        latency = 0
        final_text = ""
        prompt_text = ""
        new_title: str | None = None
        answerable = False
        confidence_result = None
        diagnostics: dict | None = None
        cancel_watcher: asyncio.Task | None = None

        if conversation_id is not None:
            if conversations is None:
                raise RuntimeError("conversation support is not configured")
            conversation = await conversations.get(context, conversation_id)
            history = await conversations.messages(context, conversation_id)
            task = asyncio.current_task()
            if task is not None:
                active_streams[conversation.id] = task
                try:
                    from core.redis import get_redis_client

                    redis_client = get_redis_client()
                    cancel_watcher = asyncio.create_task(
                        watch_redis_cancel(conversation.id, task, redis_client)
                    )
                except Exception:
                    cancel_watcher = None

        provider_name, model = await self._selection(
            context, provider_name, model, conversation
        )

        session = getattr(self._retrieval, "_session", None)
        effective_project_id = project_id or (
            getattr(conversation, "project_id", None)
            if conversation is not None
            else None
        )
        scoped_document_ids, project_block = await self._project_scope(
            session, context, effective_project_id, document_ids
        )
        if (
            conversation is not None
            and effective_project_id is not None
            and getattr(conversation, "project_id", None) is None
        ):
            conversation.project_id = effective_project_id
        exec_svc = ExecutionService(session) if session is not None else None
        run = (
            await exec_svc.start_run(
                operation="chat.stream",
                workspace_id=context.workspace.id,
                actor_user_id=context.user.id,
                project_id=effective_project_id,
                conversation_id=conversation_id,
                provider=provider_name,
                model=model,
            )
            if exec_svc is not None
            else None
        )
        run_id_str = str(run.id) if run is not None else None
        run_token = current_run_id.set(run.id) if run is not None else None
        terminal_status = "succeeded"
        error_category: str | None = None
        cancel_reason: str | None = None
        run_diag: dict = {}

        try:
            if conversation is not None and conversations is not None:
                provider = await self._create_provider(context, provider_name)
                if exec_svc is not None and run is not None:
                    async with exec_svc.span(
                        run_id=run.id,
                        operation="rewrite",
                        provider=provider_name,
                        model=model,
                    ):
                        effective_query = await conversations.rewrite_query(
                            history, query, provider
                        )
                else:
                    effective_query = await conversations.rewrite_query(
                        history, query, provider
                    )
            else:
                effective_query = query

            if exec_svc is not None and run is not None:
                async with exec_svc.span(run_id=run.id, operation="retrieve"):
                    search = await self._retrieval.search(
                        context,
                        effective_query,
                        top_k=top_k,
                        document_ids=scoped_document_ids,
                    )
            else:
                search = await self._retrieval.search(
                    context,
                    effective_query,
                    top_k=top_k,
                    document_ids=scoped_document_ids,
                )
            sources = [
                self._source_ref(item, number)
                for number, item in enumerate(search.items, start=1)
            ]
            sources_event: dict = {
                "type": "sources",
                "sources": [s.model_dump() for s in sources],
            }
            if run_id_str is not None:
                sources_event["run_id"] = run_id_str
            yield sources_event
            if is_disconnected and await is_disconnected():
                terminal_status = "disconnected"
                error_category = "client_disconnect"
                run_diag["persisted_on_disconnect"] = conversation is not None
                return

            diagnostics = {
                "rewritten_query": effective_query,
                "retrieval_ms": search.retrieval_ms,
                "reranked": search.reranked,
                "cache_hit": search.cache_hit,
                "used_memory_ids": [],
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
            if not search.answerable or not search.items:
                final_text = "I don't know"
                confidence_result = await compute_answer_confidence(
                    answer=final_text,
                    answerable=False,
                    search_items=search.items,
                    valid_source_numbers=set(),
                )
                yield {"type": "token", "text": final_text}
                yield {
                    "type": "confidence",
                    "confidence_score": confidence_result.score,
                    "confidence_level": confidence_result.level,
                    "confidence_breakdown": confidence_result.breakdown,
                    "retrieval_diagnostics": diagnostics,
                }
                done_event: dict = {
                    "type": "done",
                    "answer": final_text,
                    "citations": [],
                    "answerable": False,
                    "conversation_id": conversation_id,
                    "provider": provider_name,
                    "model": model,
                }
                if run_id_str is not None:
                    done_event["run_id"] = run_id_str
                yield done_event
                run_diag.update(
                    {
                        "answerable": False,
                        "cache_hit": search.cache_hit,
                        "source_count": len(sources),
                    }
                )
                return

            built = build_context(search.items, settings.prompt_context_token_budget)
            if not built.sources:
                final_text = "I don't know"
                yield {"type": "token", "text": final_text}
                done_event = {
                    "type": "done",
                    "answer": final_text,
                    "citations": [],
                    "answerable": False,
                    "conversation_id": conversation_id,
                    "provider": provider_name,
                    "model": model,
                }
                if run_id_str is not None:
                    done_event["run_id"] = run_id_str
                yield done_event
                run_diag.update({"answerable": False, "source_count": len(sources)})
                return

            if exec_svc is not None and run is not None:
                async with exec_svc.span(run_id=run.id, operation="memory.retrieve"):
                    memory_block, used_memory_ids = await self._memory_block(
                        context,
                        query_text=effective_query,
                        project_id=effective_project_id,
                        session_id=conversation_id,
                        memory_enabled=memory_enabled,
                    )
            else:
                memory_block, used_memory_ids = await self._memory_block(
                    context,
                    query_text=effective_query,
                    project_id=effective_project_id,
                    session_id=conversation_id,
                    memory_enabled=memory_enabled,
                )
            if diagnostics is not None:
                diagnostics["used_memory_ids"] = used_memory_ids
            sys_prompt = SYSTEM_PROMPT
            if project_block:
                sys_prompt = f"{sys_prompt}\n\n{project_block}"
            if memory_block:
                sys_prompt = f"{sys_prompt}\n\n{memory_block}"
            messages = [ChatMessage(role="system", content=sys_prompt)]
            if conversation is not None and conversations is not None:
                for item in conversations.truncate_history(history):
                    if item.role in ("user", "assistant"):
                        messages.append(
                            ChatMessage(role=item.role, content=item.content)
                        )
            messages.append(
                ChatMessage(
                    role="user",
                    content=f"Question: {effective_query}\n\n{built.text}",
                )
            )
            prompt_text = "\n".join(message.content for message in messages)
            if provider is None:
                provider = await self._create_provider(context, provider_name)
            if (
                conversation is not None
                and conversations is not None
                and not history
                and conversation.title == "New conversation"
            ):
                new_title = await conversations.generate_title(query, provider)

            started = time.monotonic()
            stopped = False
            gen_span = (
                await exec_svc.start_span(
                    run_id=run.id,
                    operation="generate",
                    provider=provider_name,
                    model=model,
                )
                if exec_svc is not None and run is not None
                else None
            )
            stream = provider.stream(
                messages,
                max_tokens=settings.chat_max_tokens,
                **_model_options(provider, "stream", model),
            )
            gen_outcome = "succeeded"
            try:
                async for event in stream:
                    if is_disconnected and await is_disconnected():
                        stopped = True
                        gen_outcome = "disconnected"
                        break
                    if isinstance(event, TextDelta):
                        collected.append(event.text)
                        yield {"type": "token", "text": event.text}
                    elif isinstance(event, Usage):
                        usage = event
                    elif isinstance(event, Error):
                        raise RuntimeError(event.message)
            except asyncio.CancelledError:
                gen_outcome = "cancelled"
                if exec_svc is not None and gen_span is not None:
                    await exec_svc.finish_span(
                        gen_span, status="cancelled", error_category="cancelled"
                    )
                raise
            except Exception as exc:
                gen_outcome = "failed"
                if exec_svc is not None and gen_span is not None:
                    await exec_svc.finish_span(
                        gen_span,
                        status="failed",
                        error_category=classify_error(exc),
                        diagnostics={"error_type": type(exc).__name__},
                    )
                raise
            else:
                if exec_svc is not None and gen_span is not None:
                    await exec_svc.finish_span(
                        gen_span,
                        status="disconnected" if stopped else "succeeded",
                        error_category="client_disconnect" if stopped else None,
                    )
            finally:
                aclose = getattr(stream, "aclose", None)
                if aclose:
                    await aclose()
                latency = int((time.monotonic() - started) * 1000)
                if session is not None and run is not None:
                    partial_text = "".join(collected)
                    await self._record_usage_event(
                        session,
                        event_key=f"run:{run.id}:generate:1",
                        operation="generate",
                        outcome=gen_outcome,
                        workspace_id=context.workspace.id,
                        actor_user_id=context.user.id,
                        run_id=run.id,
                        provider=provider_name,
                        model=model,
                        usage=usage,
                        prompt_text=(
                            prompt_text
                            if (usage is not None or gen_outcome == "succeeded")
                            else ""
                        ),
                        output_text=partial_text,
                        latency_ms=latency,
                        provenance="live",
                    )

            final_text = "".join(collected) or "I don't know"
            answerable = final_text != "I don't know"
            if stopped:
                terminal_status = "disconnected"
                error_category = "client_disconnect"
                run_diag["persisted_on_disconnect"] = conversation is not None
                return
            citations = [
                Citation(
                    number=item.number,
                    chunk_id=item.chunk_id,
                    document_id=item.document_id,
                    filename=item.filename,
                    page_number=item.page_number,
                    heading_path=item.heading_path,
                )
                for item in parse_citations(final_text, built.sources)
            ]
            confidence_result = await compute_answer_confidence(
                answer=final_text,
                answerable=answerable,
                search_items=search.items,
                valid_source_numbers={s.number for s in sources},
                context_text=built.text,
            )
            yield {
                "type": "confidence",
                "confidence_score": confidence_result.score,
                "confidence_level": confidence_result.level,
                "confidence_breakdown": confidence_result.breakdown,
                "retrieval_diagnostics": diagnostics,
            }
            done_event = {
                "type": "done",
                "answer": final_text,
                "citations": [
                    {
                        **item.model_dump(),
                        "chunk_id": str(item.chunk_id),
                        "document_id": str(item.document_id),
                    }
                    for item in citations
                ],
                "answerable": answerable,
                "tokens": {
                    "input": usage.input_tokens if usage else count_tokens(prompt_text),
                    "output": usage.output_tokens
                    if usage
                    else count_tokens(final_text),
                    "estimated": usage is None,
                },
                "conversation_id": conversation_id,
                "provider": provider_name,
                "model": model,
            }
            if run_id_str is not None:
                done_event["run_id"] = run_id_str
            yield done_event
            run_diag.update(
                {
                    "answerable": answerable,
                    "cache_hit": search.cache_hit,
                    "reranked": search.reranked,
                    "source_count": len(sources),
                }
            )
        except asyncio.CancelledError:
            final_text = "".join(collected)
            terminal_status = "cancelled"
            error_category = "cancelled"
            cancel_reason = "stream_cancelled"
            raise
        except Exception as exc:
            final_text = "".join(collected)
            terminal_status = "failed"
            error_category = classify_error(exc)
            run_diag["error_type"] = type(exc).__name__
            err_event: dict = {"type": "error", "message": str(exc)}
            if run_id_str is not None:
                err_event["run_id"] = run_id_str
            yield err_event
        finally:
            if provider is not None:
                close = getattr(provider, "close", None)
                if close:
                    await close()
            if (
                conversation is not None
                and conversations is not None
            ):
                await self._persist(
                    conversations,
                    conversation,
                    query,
                    final_text or "I don't know",
                    provider_name,
                    citations,
                    usage,
                    latency,
                    new_title,
                    prompt_text,
                    answerable=final_text != "I don't know",
                    model=model,
                    confidence_score=(
                        confidence_result.score if confidence_result else None
                    ),
                    confidence_level=(
                        confidence_result.level if confidence_result else None
                    ),
                    confidence_breakdown=(
                        confidence_result.breakdown if confidence_result else None
                    ),
                    retrieval_diagnostics=diagnostics,
                )
            if exec_svc is not None and run is not None:
                await exec_svc.finish_run(
                    run,
                    status=terminal_status,
                    error_category=error_category,
                    cancel_reason=cancel_reason,
                    diagnostics=run_diag or None,
                )
                if conversation is None and hasattr(session, "commit"):
                    await session.commit()
            if run_token is not None:
                current_run_id.reset(run_token)
            if cancel_watcher is not None:
                cancel_watcher.cancel()
            if conversation is not None:
                active_streams.pop(conversation.id, None)

    async def regenerate_last(
        self,
        context: WorkspaceContext,
        conversation_id: uuid.UUID,
        provider_name: str | None = None,
    ) -> ChatResponse:
        """Replace the last assistant answer with a fresh one (no new user turn)."""
        if self._conversations is None:
            raise RuntimeError("conversation support is not configured")
        conversations = self._conversations
        await conversations.get(context, conversation_id)
        history = await conversations.messages(context, conversation_id)
        user_turns = [item for item in history if item.role == "user"]
        if not user_turns:
            from services.exceptions import ConversationNotFoundError

            raise ConversationNotFoundError()
        query = user_turns[-1].content
        await conversations.delete_last_turn(conversation_id)
        return await self.answer(
            context,
            query,
            provider_name=provider_name,
            conversation_id=conversation_id,
        )

    @staticmethod
    def _source_ref(item, number: int) -> SourceRef:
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
