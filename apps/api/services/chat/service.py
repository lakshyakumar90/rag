"""ChatService: grounded RAG answering and streaming over conversations."""

from __future__ import annotations

import asyncio
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

from core.config import get_settings
from core.prompting import build_context
from providers.llm.base import LLMProvider
from providers.llm.types import Error, TextDelta, Usage
from schemas import ChatResponse, Citation, SourceRef
from services.ai_settings import AISettingsService
from services.chat import cancel, context as chat_ctx, persistence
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


class ChatService:
    """Orchestrates grounded RAG answering, streaming, and persistence."""

    def __init__(
        self,
        retrieval: RetrievalService,
        conversations: ConversationService | None = None,
        defaults: AISettingsService | None = None,
    ) -> None:
        self._retrieval = retrieval
        self._conversations = conversations
        self._defaults = defaults

    async def _create_provider(self, context: WorkspaceContext, name: str):
        if name.startswith("config:") and self._defaults is not None:
            return await self._defaults.provider_for(context.user.id, name)
        pkg = sys.modules.get("services.chat")
        factory = getattr(pkg, "create_llm_provider", None)
        if factory is None:
            from providers.llm.registry import create_llm_provider as factory
        return factory(name)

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
        return provider_name, model or chat_ctx.model_name(provider_name)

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
        scoped_document_ids, project_block = await chat_ctx.load_project_scope(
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
                chat_ctx.source_ref(item, number)
                for number, item in enumerate(search.items, start=1)
            ]
            used_memory_ids: list[str] = []
            if not search.answerable or not search.items:
                answer_text = "I don't know"
                citations: list = []
                sources = sources_refs
                usage = None
                latency = 0
            else:
                built = build_context(
                    search.items, settings.prompt_context_token_budget
                )
                if not built.sources:
                    answer_text = "I don't know"
                    citations, sources, usage, latency = [], sources_refs, None, 0
                else:
                    if exec_svc is not None and run is not None:
                        async with exec_svc.span(
                            run_id=run.id, operation="memory.retrieve"
                        ):
                            memory_block, used_memory_ids = (
                                await chat_ctx.load_memory_block(
                                    self._retrieval,
                                    context,
                                    query_text=effective_query,
                                    project_id=effective_project_id,
                                    session_id=conversation_id,
                                    memory_enabled=memory_enabled,
                                )
                            )
                    else:
                        memory_block, used_memory_ids = (
                            await chat_ctx.load_memory_block(
                                self._retrieval,
                                context,
                                query_text=effective_query,
                                project_id=effective_project_id,
                                session_id=conversation_id,
                                memory_enabled=memory_enabled,
                            )
                        )
                    messages = chat_ctx.build_chat_messages(
                        effective_query=effective_query,
                        context_text=built.text,
                        conversations=conversations,
                        conversation=conversation,
                        history=history,
                        project_block=project_block,
                        memory_block=memory_block,
                    )
                    if provider is None:
                        provider = llm_override or await self._create_provider(
                            context, provider_name
                        )
                    started = time.monotonic()
                    prompt_text = "\n".join(m.content for m in messages)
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
                                    **chat_ctx.model_options(
                                        provider, "complete", model
                                    ),
                                )
                        else:
                            completion = await provider.complete(
                                messages,
                                max_tokens=settings.chat_max_tokens,
                                **chat_ctx.model_options(provider, "complete", model),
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
                            await persistence.record_usage_event(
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
                                output_text=completion.text if completion else "",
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
                    citations = chat_ctx.build_citations(answer_text, built.sources)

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
            diagnostics = chat_ctx.build_diagnostics(
                effective_query, search, used_memory_ids
            )
            if (
                active_policy.persist_conversation
                and conversation is not None
                and conversations is not None
            ):
                await persistence.persist_turn(
                    session,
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
                cancel.active_streams[conversation.id] = task
                try:
                    from core.redis import get_redis_client

                    redis_client = get_redis_client()
                    cancel_watcher = asyncio.create_task(
                        cancel.watch_redis_cancel(conversation.id, task, redis_client)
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
        scoped_document_ids, project_block = await chat_ctx.load_project_scope(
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

            yield {"type": "thinking", "step": "Searching workspace documents…"}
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
                chat_ctx.source_ref(item, number)
                for number, item in enumerate(search.items, start=1)
            ]
            if sources:
                seen_files: list[str] = []
                for src in sources:
                    label = (
                        f"{src.filename} (p. {src.page_number})"
                        if src.page_number
                        else src.filename
                    )
                    if label not in seen_files:
                        seen_files.append(label)
                    if len(seen_files) >= 3:
                        break
                yield {
                    "type": "thinking",
                    "step": f"Reading {', '.join(seen_files)}…",
                }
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

            diagnostics = chat_ctx.build_diagnostics(effective_query, search)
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

            yield {
                "type": "thinking",
                "step": "Checking workspace & project memory…",
            }
            if exec_svc is not None and run is not None:
                async with exec_svc.span(run_id=run.id, operation="memory.retrieve"):
                    memory_block, used_memory_ids = await chat_ctx.load_memory_block(
                        self._retrieval,
                        context,
                        query_text=effective_query,
                        project_id=effective_project_id,
                        session_id=conversation_id,
                        memory_enabled=memory_enabled,
                    )
            else:
                memory_block, used_memory_ids = await chat_ctx.load_memory_block(
                    self._retrieval,
                    context,
                    query_text=effective_query,
                    project_id=effective_project_id,
                    session_id=conversation_id,
                    memory_enabled=memory_enabled,
                )
            diagnostics["used_memory_ids"] = used_memory_ids
            messages = chat_ctx.build_chat_messages(
                effective_query=effective_query,
                context_text=built.text,
                conversations=conversations,
                conversation=conversation,
                history=history,
                project_block=project_block,
                memory_block=memory_block,
            )
            prompt_text = "\n".join(m.content for m in messages)
            if provider is None:
                provider = await self._create_provider(context, provider_name)
            if (
                conversation is not None
                and conversations is not None
                and not history
                and conversation.title == "New conversation"
            ):
                new_title = await conversations.generate_title(query, provider)

            yield {"type": "thinking", "step": "Forming your answer…"}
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
                **chat_ctx.model_options(provider, "stream", model),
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
                    await persistence.record_usage_event(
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
                        output_text="".join(collected),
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
            citations = chat_ctx.build_citations(final_text, built.sources)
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
                    "output": (
                        usage.output_tokens if usage else count_tokens(final_text)
                    ),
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
            if conversation is not None and conversations is not None:
                await persistence.persist_turn(
                    session,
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
                cancel.active_streams.pop(conversation.id, None)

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
