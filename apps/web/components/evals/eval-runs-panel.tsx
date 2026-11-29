"use client";

import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { Badge } from "../ui/badge";
import { Card } from "../ui/card";
import type { EvalDataset, EvalRun, EvalRunDetail } from "../../lib/api/client";
import { fmtPct } from "./accuracy-trend-chart";

export function EvalRunsTable({
  runs,
  datasets,
  selectedRunId,
  onSelectRun,
}: {
  runs: EvalRun[];
  datasets?: EvalDataset[];
  selectedRunId: string | null;
  onSelectRun: (runId: string) => void;
}) {
  const datasetNames = new Map((datasets ?? []).map((ds) => [ds.id, ds.name]));
  return (
    <Card className="space-y-4 p-5">
      <h2 className="text-sm font-semibold">Run History</h2>
      {runs.length === 0 ? (
        <p className="text-xs text-muted-foreground">No evaluation runs yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-muted-foreground">
              <tr>
                <th className="py-2 pr-3">Run</th>
                <th className="py-2 pr-3">Dataset</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3 text-right">Cases</th>
                <th className="py-2 pr-3 text-right">Recall@5</th>
                <th className="py-2 pr-3 text-right">MRR</th>
                <th className="py-2 pr-3 text-right">Faithfulness</th>
                <th className="py-2 pr-3 text-right">Relevancy</th>
                <th className="py-2 pr-3 text-right">Citation Acc</th>
                <th className="py-2 text-right">Ran</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border font-mono">
              {runs.map((run) => (
                <tr
                  key={run.id}
                  onClick={() => onSelectRun(run.id)}
                  className={`cursor-pointer transition-colors hover:bg-muted/40 ${
                    selectedRunId === run.id ? "bg-accent/5" : ""
                  }`}
                >
                  <td className="py-2.5 pr-3 text-foreground">{run.id.slice(0, 8)}</td>
                  <td className="py-2.5 pr-3 font-sans text-foreground">
                    {datasetNames.get(run.dataset_id) ?? run.dataset_id.slice(0, 8)}
                  </td>
                  <td className="py-2.5 pr-3 font-sans">
                    <Badge tone={run.status === "completed" ? "accent" : "neutral"}>
                      {run.status}
                    </Badge>
                  </td>
                  <td className="py-2.5 pr-3 text-right">
                    {run.completed_cases}/{run.total_cases}
                  </td>
                  <td className="py-2.5 pr-3 text-right">{fmtPct(run.recall_at_k)}</td>
                  <td className="py-2.5 pr-3 text-right">{fmtPct(run.mrr)}</td>
                  <td className="py-2.5 pr-3 text-right">{fmtPct(run.faithfulness)}</td>
                  <td className="py-2.5 pr-3 text-right">{fmtPct(run.answer_relevancy)}</td>
                  <td className="py-2.5 pr-3 text-right">{fmtPct(run.citation_accuracy)}</td>
                  <td className="py-2.5 text-right font-sans text-muted-foreground">
                    {new Date(run.created_at).toLocaleDateString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

export function EvalCaseBreakdown({ detail }: { detail: EvalRunDetail }) {
  return (
    <Card className="space-y-3 p-5">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">
          Run {detail.id.slice(0, 8)} — Case Breakdown ({detail.failures.length}{" "}
          failures)
        </h2>
      </div>
      <div className="divide-y divide-border rounded-xl border border-border">
        {detail.results.map((res) => (
          <div key={res.id} className="space-y-1.5 p-4 text-xs">
            <div className="flex items-center justify-between gap-2">
              <p className="font-medium text-foreground">{res.question}</p>
              {res.passed ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 font-medium text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 size={12} /> Pass
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/10 px-2 py-0.5 font-medium text-rose-600 dark:text-rose-400">
                  <AlertTriangle size={12} /> Fail
                </span>
              )}
            </div>
            <p className="text-muted-foreground">
              Answer: {res.generated_answer || "—"}
            </p>
            <div className="flex flex-wrap gap-3 font-mono text-[11px] text-muted-foreground">
              <span>Recall: {fmtPct(res.recall_at_k)}</span>
              <span>Faithfulness: {fmtPct(res.faithfulness)}</span>
              <span>Relevancy: {fmtPct(res.answer_relevancy)}</span>
              <span>Citation: {fmtPct(res.citation_accuracy)}</span>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
