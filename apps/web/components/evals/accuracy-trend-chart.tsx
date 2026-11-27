"use client";

import type { EvalRun } from "../../lib/api/client";

export function fmtPct(val: number | null | undefined): string {
  if (val === null || val === undefined) return "—";
  return `${Math.round(val * 100)}%`;
}

export function AccuracyTrendChart({ runs }: { runs: EvalRun[] }) {
  const ordered = [...runs].reverse().slice(-10);
  if (ordered.length === 0) return null;

  const width = 640;
  const height = 180;
  const padX = 34;
  const padY = 18;
  const plotW = width - padX * 2;
  const plotH = height - padY * 2;

  const series: {
    key: keyof EvalRun;
    label: string;
    color: string;
  }[] = [
    { key: "recall_at_k", label: "Recall@5", color: "#0ea5e9" },
    { key: "faithfulness", label: "Faithfulness", color: "#10b981" },
    { key: "answer_relevancy", label: "Relevancy", color: "#8b5cf6" },
    { key: "citation_accuracy", label: "Citation Acc", color: "#f59e0b" },
  ];

  const xFor = (idx: number) =>
    ordered.length === 1
      ? padX + plotW / 2
      : padX + (idx / (ordered.length - 1)) * plotW;
  const yFor = (val: number) => padY + (1 - Math.max(0, Math.min(1, val))) * plotH;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-4 text-xs">
        {series.map((s) => (
          <span key={s.label} className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: s.color }}
            />
            <span className="text-muted-foreground">{s.label}</span>
          </span>
        ))}
      </div>
      <div className="overflow-x-auto rounded-xl border border-border bg-surface/60 p-3">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-44 w-full min-w-[420px]"
          role="img"
          aria-label="Evaluation accuracy trend chart"
        >
          {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
            const y = yFor(tick);
            return (
              <g key={tick}>
                <line
                  x1={padX}
                  x2={width - padX}
                  y1={y}
                  y2={y}
                  stroke="currentColor"
                  strokeOpacity={0.1}
                  strokeDasharray="3 3"
                />
                <text
                  x={4}
                  y={y + 3}
                  fontSize="9"
                  fill="currentColor"
                  opacity={0.5}
                  fontFamily="monospace"
                >
                  {Math.round(tick * 100)}%
                </text>
              </g>
            );
          })}

          {series.map((s) => {
            const pts = ordered
              .map((run, idx) => {
                const raw = run[s.key];
                if (typeof raw !== "number") return null;
                return { x: xFor(idx), y: yFor(raw), val: raw };
              })
              .filter(Boolean) as { x: number; y: number; val: number }[];
            if (pts.length === 0) return null;
            const d = pts
              .map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
              .join(" ");
            return (
              <g key={s.label}>
                {pts.length > 1 ? (
                  <path
                    d={d}
                    fill="none"
                    stroke={s.color}
                    strokeWidth={2.2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                ) : null}
                {pts.map((p, idx) => (
                  <circle
                    key={idx}
                    cx={p.x}
                    cy={p.y}
                    r={3.5}
                    fill={s.color}
                    stroke="var(--background)"
                    strokeWidth={1.5}
                  />
                ))}
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}
