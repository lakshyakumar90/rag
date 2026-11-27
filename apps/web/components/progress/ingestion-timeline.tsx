"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  Clock3,
  Database,
  FileSearch,
  FileText,
  Layers3,
  LoaderCircle,
  Scissors,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { Document } from "../../lib/api/client";
import { formatBytes, progressInfo } from "../../lib/progress";
import { cn } from "../../lib/utils";
import { ProgressBar } from "../ui/progress-bar";

type Step = {
  key: string;
  label: string;
  description: string;
  icon: LucideIcon;
  count?: string;
  substeps?: string[];
};

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function pair(current: number | null, total: number | null): string | undefined {
  return current !== null && total !== null ? `${current} / ${total}` : undefined;
}

/** The ordered, factual pipeline for one document. No invented timings. */
function buildSteps(document: Document): Step[] {
  const pages = num(document.pages_total);
  const sections = num(document.sections_total);
  const chunks = num(document.chunks_total);
  const ocrTotal = num(document.ocr_pages_total);
  const ocrDone = num(document.ocr_pages_done);
  const uploadTotal = num(document.upload_total);

  const steps: Step[] = [
    {
      key: "uploading",
      label: "Uploading file",
      description: uploadTotal
        ? `${formatBytes(document.upload_bytes)} of ${formatBytes(uploadTotal)} received`
        : "Transferring the file to storage",
      icon: UploadCloud,
      count: pair(num(document.upload_bytes), uploadTotal),
    },
    {
      key: "queued",
      label: "Queued for indexing",
      description: "Waiting for an indexing worker",
      icon: Clock3,
    },
    {
      key: "reading",
      label: "Reading pages",
      description: pages ? `Reading ${pages} pages of text` : "Extracting the document text",
      icon: FileText,
      count: pair(num(document.pages_done), pages),
    },
  ];

  if (ocrTotal || ocrDone || document.ingestion_stage === "ocr") {
    steps.push({
      key: "ocr",
      label: "Recovering text with OCR",
      description: ocrTotal ? `Scanned ${ocrTotal} pages` : "Recovering text from scanned pages",
      icon: FileSearch,
      count: pair(ocrDone, ocrTotal),
    });
  }

  const chunkSubsteps = [
    sections ? `Section boundaries: ${document.sections_done} of ${sections} processed` : null,
    `Chunks created: ${document.chunks_done}`,
    pages ? `Pages covered: ${document.pages_done} of ${pages}` : null,
  ].filter((line): line is string => Boolean(line));

  steps.push(
    {
      key: "chunking",
      label: "Chunking document",
      description: "Splitting text into retrievable pieces",
      icon: Scissors,
      count: pair(num(document.sections_done), sections ?? pages ?? chunks),
      substeps: chunkSubsteps,
    },
    {
      key: "embedding",
      label: "Embedding chunks",
      description: "Computing vectors for retrieval",
      icon: Sparkles,
      count: pair(num(document.chunks_embedded), chunks),
    },
    {
      key: "indexing",
      label: "Indexing for search",
      description: "Confirming chunks in the search index",
      icon: Database,
      count: pair(num(document.chunks_indexed), chunks),
    },
    {
      key: "ready",
      label: "Ready to search",
      description: "Sources are available to chat and citations",
      icon: Layers3,
      count: chunks !== null ? `${chunks} chunks` : undefined,
    },
  );

  return steps;
}

function stageKey(document: Document): string {
  if (document.status === "ready") return "ready";
  if (document.status === "failed") return "failed";
  const stage = document.ingestion_stage ?? "queued";
  return stage === "extracting" ? "reading" : stage;
}

/**
 * A Claude-Code-style step timeline for document ingestion. Each row is backed
 * by a real ingestion stage; nested lines show only values the API reported.
 */
export function IngestionTimeline({
  document,
  defaultOpen = false,
}: {
  document: Document;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const steps = buildSteps(document);
  const stage = stageKey(document);
  const currentIndex = stage === "failed" ? -1 : steps.findIndex((step) => step.key === stage);
  const info = progressInfo(document);
  const complete = document.status === "ready";
  const failed = document.status === "failed";

  return (
    <div className="panel result-in mt-3 overflow-hidden p-4 sm:p-5">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-controls={`pipeline-${document.id}`}
        className="flex w-full items-center gap-3 text-left"
      >
        <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
          <LoaderCircle size={15} className={complete || failed ? "" : "animate-spin"} aria-hidden="true" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-semibold">Ingestion pipeline</span>
            <span className="tabular rounded-full border border-border bg-background px-2 py-0.5 text-[10px] text-muted-foreground">
              {failed ? "stopped" : complete ? "complete" : `${Math.max(currentIndex + 1, 1)} / ${steps.length}`}
            </span>
          </span>
          <span className="mt-1 block truncate text-[12px] text-muted-foreground">{info.detail}</span>
        </span>
        <ChevronDown
          size={16}
          className={`shrink-0 text-muted-foreground transition-transform duration-200 ${open ? "rotate-180" : ""}`}
          aria-hidden="true"
        />
      </button>

      {!complete && !failed ? (
        <div className="mt-3">
          <ProgressBar
            percent={document.progress_percent}
            label={`${document.filename}: ${info.label}. ${info.detail}`}
          />
        </div>
      ) : null}

      {open ? (
        <ol id={`pipeline-${document.id}`} className="mt-4 space-y-0">
          {steps.map((step, index) => {
            const done = complete || index < currentIndex || (failed && index === 0 && stage === "failed");
            const active = !complete && !failed && index === currentIndex;
            const isFailed = failed && index === Math.max(currentIndex, 0);
            const Icon = step.icon;
            const last = index === steps.length - 1;

            return (
              <li key={step.key} className="relative flex gap-3 pb-3 last:pb-0">
                {!last ? (
                  <span
                    aria-hidden="true"
                    className={cn(
                      "absolute left-[11px] top-6 h-[calc(100%-12px)] w-px",
                      done ? "bg-accent" : "bg-border",
                    )}
                  />
                ) : null}

                <span
                  className={cn(
                    "relative z-10 grid size-[23px] shrink-0 place-items-center rounded-full border text-[10px]",
                    done && "border-accent bg-accent text-accent-foreground",
                    active && "step-pulse border-accent bg-accent/10 text-accent",
                    isFailed && "border-destructive bg-destructive/10 text-destructive",
                    !done && !active && !isFailed && "border-border bg-surface text-muted-foreground",
                  )}
                >
                  {done ? (
                    <Check size={13} strokeWidth={2.6} aria-hidden="true" />
                  ) : isFailed ? (
                    <AlertTriangle size={12} aria-hidden="true" />
                  ) : active ? (
                    <span className="size-1.5 rounded-full bg-accent" aria-hidden="true" />
                  ) : (
                    <Icon size={11} strokeWidth={1.8} aria-hidden="true" />
                  )}
                </span>

                <div className="min-w-0 flex-1 pt-0.5">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <span
                      className={cn(
                        "text-[12px] font-medium leading-5",
                        active ? "text-accent" : done ? "text-foreground" : "text-muted-foreground",
                      )}
                    >
                      {step.label}
                    </span>
                    {(done || active) && step.count ? (
                      <span className="tabular text-[11px] text-muted-foreground">{step.count}</span>
                    ) : null}
                  </div>
                  <p className="text-[11px] leading-4 text-muted-foreground">{step.description}</p>

                  {active && step.substeps?.length ? (
                    <ul className="mt-2 space-y-1.5 rounded-lg border border-border bg-background/70 p-2.5">
                      {step.substeps.map((line) => (
                        <li key={line} className="flex items-center gap-2 text-[11px] text-muted-foreground">
                          <span className="size-1 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                          <span className="tabular truncate">{line}</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ol>
      ) : null}
    </div>
  );
}
