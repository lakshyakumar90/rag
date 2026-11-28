"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ChevronDown,
  ChevronRight,
  FileText,
  MessageSquarePlus,
  RotateCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { Button } from "../ui/button";
import { ConfidenceBadge } from "../confidence-badge";
import type { RetrievalDiagnostics } from "../retrieval-inspector-drawer";
import type { AIProviderOption } from "../../lib/api/client";
import {
  CHAT_UUID_RE,
  type DisplayMessage,
  type SourceRef,
  type ToolActivity,
} from "./chat-types";

function ThinkingPanel({
  streaming,
  hasContent,
  steps,
}: {
  streaming?: boolean;
  hasContent: boolean;
  steps: string[];
}) {
  const [expanded, setExpanded] = useState(false);
  const currentStep = steps.at(-1) ?? "Thinking…";

  if (!streaming && steps.length === 0) return null;

  return (
    <div className="mb-2">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="inline-flex items-center gap-1.5 rounded-md py-0.5 text-[12px] font-medium text-muted-foreground transition-colors hover:text-foreground"
      >
        {streaming && !hasContent ? (
          <Sparkles size={13} className="shrink-0 animate-pulse text-muted-foreground" />
        ) : null}
        <span className={streaming && !hasContent ? "animate-pulse" : ""}>
          {streaming && !hasContent ? currentStep : `Thought process (${steps.length})`}
        </span>
        {steps.length > 0 ? (
          expanded ? (
            <ChevronDown size={13} className="shrink-0 opacity-70" />
          ) : (
            <ChevronRight size={13} className="shrink-0 opacity-70" />
          )
        ) : null}
      </button>
      {expanded && steps.length > 0 ? (
        <ul className="mt-1.5 space-y-1 border-l border-border pl-3 text-[12px] text-muted-foreground">
          {steps.map((step, idx) => (
            <li key={`${idx}-${step}`} className="leading-relaxed">
              {step}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function ChatMessageItem({
  message,
  isLatestAnswer,
  busy,
  regenerating,
  providerOptions,
  toolActivity,
  vote,
  feedbackPending,
  promotePending,
  onSelectSource,
  onRegenerate,
  onInspect,
  onVote,
  onOpenComment,
  onPromoteEval,
}: {
  message: DisplayMessage;
  isLatestAnswer: boolean;
  busy: boolean;
  regenerating: boolean;
  providerOptions: AIProviderOption[] | undefined;
  toolActivity: ToolActivity[] | undefined;
  vote: "up" | "down" | undefined;
  feedbackPending: boolean;
  promotePending: boolean;
  onSelectSource: (source: SourceRef) => void;
  onRegenerate: () => void;
  onInspect: (diagnostics: RetrievalDiagnostics) => void;
  onVote: (messageId: string, vote: "up" | "down") => void;
  onOpenComment: (messageId: string) => void;
  onPromoteEval: (messageId: string) => void;
}) {
  const isUnrelated =
    message.answerable === false ||
    message.content.trim().toLowerCase() === "i don't know";
  const showSources =
    !message.streaming && !isUnrelated && message.citations.length > 0;
  const hasConfidence =
    Boolean(message.confidenceLevel) ||
    (message.confidenceScore !== null && message.confidenceScore !== undefined);

  return (
    <article
      className={`min-w-0 text-[14px] leading-7 sm:text-[15px] ${
        message.role === "user"
          ? "max-w-[86%] self-end rounded-2xl rounded-br-md bg-muted px-4 py-2.5"
          : "w-full self-start"
      }`}
    >
      {message.role === "assistant" ? (
        <ThinkingPanel
          streaming={message.streaming}
          hasContent={Boolean(message.content)}
          steps={message.thinkingSteps ?? []}
        />
      ) : null}

      {message.content ? (
        <div className="break-words [&_a]:text-accent [&_li]:ml-5 [&_ol]:list-decimal [&_ul]:list-disc [&_p+p]:mt-3 [&_table]:block [&_table]:overflow-x-auto [&_code]:rounded [&_code]:bg-muted [&_code]:px-1 [&_code]:py-0.5 [&_code]:font-mono [&_code]:text-[12px] [&_pre]:overflow-x-auto [&_pre]:rounded-[8px] [&_pre]:border [&_pre]:border-border [&_pre]:bg-muted [&_pre]:p-3">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {message.content}
          </ReactMarkdown>
        </div>
      ) : null}

      {message.role === "assistant" && (message.provider || message.model) ? (
        <p className="mt-1.5 text-[11px] leading-normal text-muted-foreground">
          {providerOptions?.find((option) => option.id === message.provider)?.label ??
            message.provider ??
            "Assistant"}
          {message.model ? ` · ${message.model}` : ""}
        </p>
      ) : null}

      {message.role === "assistant" && toolActivity?.length ? (
        <div className="mt-2 flex flex-wrap gap-1.5" aria-label="Tool activity">
          {toolActivity.map((activity) => (
            <details
              key={activity.step}
              className="max-w-full rounded-[6px] border border-border px-2 py-1 text-[10px]"
            >
              <summary className="cursor-pointer font-mono">
                {activity.status === "running" ? "◌" : "✓"} step {activity.step}:{" "}
                {activity.tool}
              </summary>
              <pre className="mt-1 max-w-full whitespace-pre-wrap break-all text-muted-foreground">
                {activity.detail}
              </pre>
            </details>
          ))}
        </div>
      ) : null}

      {!message.streaming && !isUnrelated && message.agentCitations?.length ? (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {message.agentCitations.map((citation) =>
            citation.source_type === "web" && citation.url ? (
              <a
                key={citation.url + citation.number}
                href={citation.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-[6px] border border-border px-1.5 py-0.5 font-mono text-[10px] text-accent hover:bg-muted"
                title={citation.text}
              >
                [web {citation.number ?? ""}] {citation.filename}
              </a>
            ) : citation.chunk_id && citation.document_id ? (
              <Button
                key={citation.chunk_id}
                type="button"
                variant="outline"
                size="sm"
                className="h-auto max-w-full whitespace-normal py-1.5 text-left"
                onClick={() =>
                  onSelectSource({
                    chunk_id: citation.chunk_id!,
                    document_id: citation.document_id!,
                    filename: citation.filename ?? "Document",
                    number: citation.number ?? 1,
                    page_number: citation.page_number ?? null,
                    heading_path: null,
                    source_type: "workspace",
                  })
                }
              >
                <FileText size={14} className="shrink-0 text-accent" />
                <span className="min-w-0 [overflow-wrap:anywhere]">
                  [{citation.number ?? 1}] {citation.filename}
                </span>
              </Button>
            ) : (
              <span
                key={citation.chunk_id ?? citation.document_id ?? citation.number}
                className="inline-flex items-center gap-1 rounded-[6px] border border-border px-1.5 py-0.5 font-mono text-[10px] text-accent"
                title={citation.text}
              >
                [{citation.number ?? ""}] {citation.filename}
              </span>
            ),
          )}
        </div>
      ) : null}

      {showSources ? (
        <div className="mt-4 flex flex-wrap gap-2" aria-label="Sources">
          {message.citations.map((citation) => (
            <Button
              key={`${citation.chunk_id}-${citation.number}`}
              type="button"
              variant="outline"
              className="h-auto max-w-full justify-start gap-2 rounded-lg bg-surface px-2.5 py-1.5 text-left"
              onClick={() => onSelectSource(citation)}
            >
              <FileText size={14} className="shrink-0 text-accent" />
              <span className="shrink-0 text-[11px] text-accent">
                [{citation.number}]
              </span>
              <span className="min-w-0 [overflow-wrap:anywhere] whitespace-normal text-xs leading-5">
                {citation.filename}
              </span>
              {citation.page_number && (
                <span className="shrink-0 text-[11px] text-muted-foreground">
                  p. {citation.page_number}
                </span>
              )}
            </Button>
          ))}
        </div>
      ) : null}

      {message.role === "assistant" &&
      !message.streaming &&
      CHAT_UUID_RE.test(message.id) ? (
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-muted-foreground">
          {isLatestAnswer && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="size-8 rounded-lg"
              aria-label="Regenerate answer"
              title="Regenerate answer"
              disabled={busy}
              onClick={onRegenerate}
            >
              <RotateCw
                size={15}
                className={regenerating ? "animate-spin" : undefined}
              />
            </Button>
          )}
          {hasConfidence ? (
            <ConfidenceBadge
              level={message.confidenceLevel}
              score={message.confidenceScore}
              breakdown={message.confidenceBreakdown}
            />
          ) : null}
          {message.retrievalDiagnostics ? (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-8 px-2.5 text-[11px]"
              onClick={() => onInspect(message.retrievalDiagnostics!)}
            >
              Inspect
            </Button>
          ) : null}
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className={`h-8 gap-1.5 px-2.5 text-[11px] ${vote === "up" ? "text-accent" : ""}`}
            aria-label="Good answer"
            title="Good answer"
            disabled={feedbackPending}
            onClick={() => onVote(message.id, "up")}
          >
            <ThumbsUp size={13} />
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className={`h-8 gap-1.5 px-2.5 text-[11px] ${vote === "down" ? "text-accent" : ""}`}
            aria-label="Bad answer"
            title="Bad answer"
            disabled={feedbackPending}
            onClick={() => onVote(message.id, "down")}
          >
            <ThumbsDown size={13} />
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="h-8 px-2.5 text-[11px]"
            aria-label="Add feedback comment"
            title="Add a comment"
            disabled={feedbackPending}
            onClick={() => onOpenComment(message.id)}
          >
            <MessageSquarePlus size={13} />
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="h-8 px-2.5 text-[11px]"
            disabled={promotePending}
            onClick={() => onPromoteEval(message.id)}
          >
            + Eval
          </Button>
        </div>
      ) : null}
    </article>
  );
}
