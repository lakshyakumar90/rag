"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Play, Plus, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "../../../../components/ui/badge";
import { Button } from "../../../../components/ui/button";
import { Card } from "../../../../components/ui/card";
import { Input } from "../../../../components/ui/input";
import { CardGridSkeleton, RowSkeleton } from "../../../../components/ui/skeleton";
import { AccuracyTrendChart, fmtPct } from "../../../../components/evals/accuracy-trend-chart";
import { EvalCaseBreakdown, EvalRunsTable } from "../../../../components/evals/eval-runs-panel";
import { api, type EvalRun, type EvalRunDetail } from "../../../../lib/api/client";

export default function EvalsPage() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const queryClient = useQueryClient();

  const [datasetName, setDatasetName] = useState("");
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>("");
  const [newQuestion, setNewQuestion] = useState("");
  const [newExpected, setNewExpected] = useState("");
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const datasetsQuery = useQuery({
    queryKey: ["eval-datasets", workspaceId],
    queryFn: () => api.listEvalDatasets(workspaceId),
  });

  const activeDatasetId = selectedDatasetId || datasetsQuery.data?.[0]?.id || "";
  const activeDataset = datasetsQuery.data?.find((ds) => ds.id === activeDatasetId);

  const casesQuery = useQuery({
    queryKey: ["eval-cases", workspaceId, activeDatasetId],
    queryFn: () => api.listEvalCases(workspaceId, activeDatasetId),
    enabled: Boolean(activeDatasetId),
  });

  const runsQuery = useQuery({
    queryKey: ["eval-runs", workspaceId],
    queryFn: () => api.listEvalRuns(workspaceId),
  });

  const runDetailQuery = useQuery({
    queryKey: ["eval-run-detail", workspaceId, selectedRunId],
    queryFn: () => api.getEvalRunDetail(workspaceId, selectedRunId!),
    enabled: Boolean(selectedRunId),
  });

  const createDataset = useMutation({
    mutationFn: () =>
      api.createEvalDataset(workspaceId, {
        name: datasetName.trim(),
        description: "Workspace evaluation dataset",
      }),
    onSuccess: (ds) => {
      setDatasetName("");
      setSelectedDatasetId(ds.id);
      toast.success(`Dataset "${ds.name}" created`);
      void queryClient.invalidateQueries({ queryKey: ["eval-datasets", workspaceId] });
    },
    onError: () => toast.error("Failed to create dataset"),
  });

  const addCase = useMutation({
    mutationFn: () =>
      api.addEvalCase(workspaceId, activeDatasetId, {
        question: newQuestion.trim(),
        expected_answer: newExpected.trim() || undefined,
      }),
    onSuccess: () => {
      setNewQuestion("");
      setNewExpected("");
      toast.success("Eval case added");
      void queryClient.invalidateQueries({ queryKey: ["eval-datasets", workspaceId] });
      void queryClient.invalidateQueries({
        queryKey: ["eval-cases", workspaceId, activeDatasetId],
      });
    },
    onError: () => toast.error("Failed to add eval case"),
  });

  const triggerRun = useMutation({
    mutationFn: (datasetId: string) =>
      api.triggerEvalRun(workspaceId, datasetId, { top_k: 5, run_async: false }),
    onSuccess: (run) => {
      setSelectedRunId(run.id);
      toast.success("Evaluation run completed");
      void queryClient.invalidateQueries({ queryKey: ["eval-runs", workspaceId] });
    },
    onError: () => toast.error("Failed to run evaluation"),
  });

  const runs: EvalRun[] = runsQuery.data ?? [];
  const latest = runs[0];
  const detail: EvalRunDetail | undefined = runDetailQuery.data;

  const kpis = [
    {
      label: "Recall@5",
      val: latest?.recall_at_k,
      accent: "from-sky-500/15 to-transparent border-sky-500/25",
      bar: "bg-sky-500",
    },
    {
      label: "Faithfulness",
      val: latest?.faithfulness,
      accent: "from-emerald-500/15 to-transparent border-emerald-500/25",
      bar: "bg-emerald-500",
    },
    {
      label: "Answer Relevancy",
      val: latest?.answer_relevancy,
      accent: "from-violet-500/15 to-transparent border-violet-500/25",
      bar: "bg-violet-500",
    },
    {
      label: "Citation Accuracy",
      val: latest?.citation_accuracy,
      accent: "from-amber-500/15 to-transparent border-amber-500/25",
      bar: "bg-amber-500",
    },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <header className="relative overflow-hidden rounded-2xl border border-border bg-gradient-to-br from-accent/10 via-surface to-background p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-2xl border border-accent/30 bg-accent/15 text-accent">
              <FlaskConical size={20} />
            </span>
            <div>
              <h1 className="text-xl font-semibold tracking-tight">
                RAG Evaluation Studio
              </h1>
              <p className="text-sm text-muted-foreground">
                Measure retrieval precision and LLM-as-a-Judge faithfulness before shipping changes.
              </p>
            </div>
          </div>
          <Badge tone="accent">{runs.length} recorded runs</Badge>
        </div>
      </header>

      {datasetsQuery.isLoading || runsQuery.isLoading ? (
        <CardGridSkeleton cards={4} rows={4} />
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {kpis.map((kpi) => {
          const pctNum =
            typeof kpi.val === "number" ? Math.round(kpi.val * 100) : 0;
          return (
            <Card
              key={kpi.label}
              className={`bg-gradient-to-br ${kpi.accent} p-4 transition-transform hover:-translate-y-0.5`}
            >
              <p className="text-xs font-medium text-muted-foreground">
                {kpi.label}
              </p>
              <p className="mt-1.5 font-mono text-2xl font-semibold text-foreground">
                {fmtPct(kpi.val)}
              </p>
              <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${kpi.bar}`}
                  style={{ width: `${pctNum}%` }}
                />
              </div>
            </Card>
          );
        })}
      </div>

      {runs.length > 0 ? (
        <Card className="space-y-3 p-5">
          <div className="flex items-center gap-2">
            <TrendingUp size={16} className="text-accent" />
            <h2 className="text-sm font-semibold">Accuracy Trends Across Runs</h2>
          </div>
          <AccuracyTrendChart runs={runs} />
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="space-y-4 p-5">
          <h2 className="text-sm font-semibold">Golden Datasets</h2>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (datasetName.trim()) createDataset.mutate();
            }}
          >
            <Input
              value={datasetName}
              onChange={(e) => setDatasetName(e.target.value)}
              placeholder="New dataset name (e.g. Golden QA v2)"
            />
            <Button type="submit" size="sm" disabled={createDataset.isPending}>
              <Plus size={14} className="mr-1" /> Create
            </Button>
          </form>

          <div className="divide-y divide-border rounded-xl border border-border">
            {(datasetsQuery.data ?? []).length === 0 ? (
              <p className="p-4 text-xs text-muted-foreground">
                No evaluation datasets yet. Create one above or promote a chat answer.
              </p>
            ) : (
              (datasetsQuery.data ?? []).map((ds) => (
                <div
                  key={ds.id}
                  className={`flex items-center justify-between gap-3 px-3.5 py-3 text-sm transition-colors ${
                    activeDatasetId === ds.id ? "bg-accent/5" : ""
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setSelectedDatasetId(ds.id)}
                    className={`min-w-0 flex-1 text-left ${
                      activeDatasetId === ds.id ? "font-semibold text-accent" : ""
                    }`}
                  >
                    <p className="truncate">{ds.name}</p>
                    <p className="text-xs text-muted-foreground">
                      {ds.case_count} {ds.case_count === 1 ? "case" : "cases"}
                      {ds.description ? ` · ${ds.description}` : ""}
                      {" · "}
                      {new Date(ds.created_at).toLocaleDateString()}
                    </p>
                  </button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={triggerRun.isPending || ds.case_count === 0}
                    onClick={() => triggerRun.mutate(ds.id)}
                  >
                    <Play size={12} className="mr-1" /> Run Eval
                  </Button>
                </div>
              ))
            )}
          </div>
        </Card>

        <Card className="space-y-4 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold">
                {activeDataset ? `Dataset: ${activeDataset.name}` : "Eval Cases"}
              </h2>
              {activeDataset ? (
                <p className="text-xs text-muted-foreground">
                  {activeDataset.case_count}{" "}
                  {activeDataset.case_count === 1 ? "question" : "questions"} · Created{" "}
                  {new Date(activeDataset.created_at).toLocaleDateString()}
                </p>
              ) : (
                <p className="text-xs text-muted-foreground">
                  Create or select a dataset on the left to view and add questions.
                </p>
              )}
            </div>
            {activeDataset ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={triggerRun.isPending || activeDataset.case_count === 0}
                onClick={() => triggerRun.mutate(activeDataset.id)}
              >
                <Play size={12} className="mr-1" /> Run Eval
              </Button>
            ) : null}
          </div>

          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (activeDatasetId && newQuestion.trim()) addCase.mutate();
            }}
          >
            <Input
              value={newQuestion}
              onChange={(e) => setNewQuestion(e.target.value)}
              placeholder={
                activeDatasetId
                  ? "Question to evaluate..."
                  : "Select a dataset on the left first..."
              }
              disabled={!activeDatasetId}
            />
            <Input
              value={newExpected}
              onChange={(e) => setNewExpected(e.target.value)}
              placeholder="Expected answer (optional)"
              disabled={!activeDatasetId}
            />
            <Button
              type="submit"
              size="sm"
              disabled={!activeDatasetId || !newQuestion.trim() || addCase.isPending}
            >
              Add Case to Selected Dataset
            </Button>
          </form>

          <div className="space-y-2 pt-2">
            <p className="text-xs font-medium text-muted-foreground">
              Questions in {activeDataset?.name ?? "selected dataset"}
            </p>
            {!activeDatasetId ? (
              <p className="rounded-xl border border-border p-4 text-xs text-muted-foreground">
                No dataset selected.
              </p>
            ) : casesQuery.isLoading ? (
              <div className="rounded-xl border border-border p-3">
                <RowSkeleton lines={3} />
              </div>
            ) : (casesQuery.data ?? []).length === 0 ? (
              <p className="rounded-xl border border-border p-4 text-xs text-muted-foreground">
                No questions in this dataset yet. Add one above or promote a chat answer with + Eval.
              </p>
            ) : (
              <div className="max-h-80 divide-y divide-border overflow-y-auto rounded-xl border border-border">
                {(casesQuery.data ?? []).map((item, idx) => (
                  <div key={item.id} className="space-y-1.5 p-3.5 text-xs">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="font-medium text-foreground">
                        <span className="mr-1.5 font-mono text-muted-foreground">
                          #{idx + 1}
                        </span>
                        {item.question}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {item.source_message_id ? (
                          <Badge tone="accent">From chat</Badge>
                        ) : null}
                        {item.expected_document_ids?.length ? (
                          <Badge tone="neutral">
                            {item.expected_document_ids.length} expected doc
                            {item.expected_document_ids.length === 1 ? "" : "s"}
                          </Badge>
                        ) : null}
                      </div>
                    </div>
                    {item.expected_answer ? (
                      <p className="text-muted-foreground">
                        <span className="font-medium text-foreground/80">Expected:</span>{" "}
                        {item.expected_answer}
                      </p>
                    ) : (
                      <p className="text-[11px] italic text-muted-foreground">
                        No expected answer provided (evaluated on retrieval, faithfulness, relevancy & citations).
                      </p>
                    )}
                    <p className="text-[11px] text-muted-foreground">
                      Added {new Date(item.created_at).toLocaleString()}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>
      </div>

      <EvalRunsTable
        runs={runs}
        datasets={datasetsQuery.data}
        selectedRunId={selectedRunId}
        onSelectRun={setSelectedRunId}
      />

      {detail ? <EvalCaseBreakdown detail={detail} /> : null}
    </div>
  );
}
