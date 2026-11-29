"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, MessageSquare, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { ProjectBriefCard } from "../../../../../components/projects/project-brief-card";
import {
  ProjectDecisionsCard,
  ProjectTasksCard,
} from "../../../../../components/projects/project-artifacts-cards";
import { Badge } from "../../../../../components/ui/badge";
import { Button } from "../../../../../components/ui/button";
import { RowSkeleton } from "../../../../../components/ui/skeleton";
import { authFetch } from "../../../../../lib/auth-client";
import { projectsApi, type ProjectTask } from "../../../../../lib/api/projects";

export default function ProjectDetailPage() {
  const { workspaceId, projectId } = useParams<{
    workspaceId: string;
    projectId: string;
  }>();
  const queryClient = useQueryClient();
  const [weeklyArtifact, setWeeklyArtifact] = useState<{
    id: string;
    title: string;
    status: string;
    current_version: number;
  } | null>(null);
  const [weeklyMarkdown, setWeeklyMarkdown] = useState<string>("");

  async function loadArtifactMarkdown(artifactId: string) {
    try {
      const res = await authFetch(
        `/workspaces/${workspaceId}/projects/${projectId}/artifacts/${artifactId}/export`,
      );
      if (res.ok) {
        setWeeklyMarkdown(await res.text());
      }
    } catch {
      // Keep banner visible even if markdown fetch fails.
    }
  }

  const overview = useQuery({
    queryKey: ["project-overview", workspaceId, projectId],
    queryFn: () => projectsApi.overview(workspaceId, projectId),
  });

  const revisions = useQuery({
    queryKey: ["project-revisions", workspaceId, projectId],
    queryFn: () => projectsApi.revisions(workspaceId, projectId),
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["projects", workspaceId] });
    queryClient.invalidateQueries({
      queryKey: ["project-overview", workspaceId, projectId],
    });
    queryClient.invalidateQueries({
      queryKey: ["project-revisions", workspaceId, projectId],
    });
  };

  const createBrief = useMutation({
    mutationFn: ({ summary, approve }: { summary: string; approve: boolean }) =>
      projectsApi.createBrief(workspaceId, projectId, { summary, approve }),
    onSuccess: () => {
      invalidate();
      toast.success("Brief saved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const approveBrief = useMutation({
    mutationFn: (briefId: string) =>
      projectsApi.approveBrief(workspaceId, projectId, briefId),
    onSuccess: () => {
      invalidate();
      toast.success("Brief approved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const createDecision = useMutation({
    mutationFn: ({
      kind,
      title,
      content,
    }: {
      kind: "decision" | "constraint" | "open_question";
      title: string;
      content: string;
    }) =>
      projectsApi.createDecision(workspaceId, projectId, {
        kind,
        title,
        content,
        approve: kind !== "open_question",
      }),
    onSuccess: () => {
      invalidate();
      toast.success("Recorded");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const approveDecision = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      projectsApi.approveDecision(workspaceId, projectId, id, version),
    onSuccess: () => {
      invalidate();
      toast.success("Approved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const createTask = useMutation({
    mutationFn: (title: string) =>
      projectsApi.createTask(workspaceId, projectId, { title }),
    onSuccess: () => {
      invalidate();
      toast.success("Task added");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const updateTaskState = useMutation({
    mutationFn: ({
      taskId,
      version,
      state,
    }: {
      taskId: string;
      version: number;
      state: ProjectTask["state"];
    }) =>
      projectsApi.updateTaskState(workspaceId, projectId, taskId, version, state),
    onSuccess: () => invalidate(),
    onError: (err: Error) => toast.error(err.message),
  });

  const generateWeeklyUpdate = useMutation({
    mutationFn: async () => {
      const res = await authFetch(
        `/workspaces/${workspaceId}/projects/${projectId}/workflows/weekly-update`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            idempotency_key: `weekly-${projectId}-${Date.now()}`,
            execute_now: true,
          }),
        },
      );
      if (!res.ok) throw new Error("Failed to generate weekly update");
      return (await res.json()) as {
        artifact: {
          id: string;
          title: string;
          status: string;
          current_version: number;
        } | null;
      };
    },
    onSuccess: (data) => {
      setWeeklyArtifact(data.artifact);
      if (data.artifact) {
        void loadArtifactMarkdown(data.artifact.id);
      }
      toast.success("Weekly update draft generated");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const approveArtifact = useMutation({
    mutationFn: async (artifactId: string) => {
      const res = await authFetch(
        `/workspaces/${workspaceId}/projects/${projectId}/artifacts/${artifactId}/approve`,
        { method: "POST" },
      );
      if (!res.ok) throw new Error("Approve failed");
      return (await res.json()) as {
        id: string;
        title: string;
        status: string;
        current_version: number;
      };
    },
    onSuccess: (art) => {
      setWeeklyArtifact(art);
      void loadArtifactMarkdown(art.id);
      toast.success("Weekly update approved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5">
      <div className="flex items-center gap-2">
        <Link href={`/workspaces/${workspaceId}/projects`}>
          <Button variant="ghost" size="sm" className="gap-1.5 px-2 text-muted-foreground">
            <ArrowLeft className="h-4 w-4" />
            All Projects
          </Button>
        </Link>
      </div>

      {overview.isLoading ? (
        <RowSkeleton lines={6} />
      ) : overview.data ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card p-5">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold">{overview.data.project.name}</h2>
                <Badge>{overview.data.project.visibility}</Badge>
              </div>
              {overview.data.project.description ? (
                <p className="mt-1 text-[13px] text-muted-foreground">
                  {overview.data.project.description}
                </p>
              ) : null}
              <p className="mt-1 text-[11px] text-muted-foreground">
                {overview.data.visible_document_count} visible documents ·{" "}
                {overview.data.conversation_count} conversations
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                title="Summarizes recent project briefs, decisions, and tasks into a draft report"
                disabled={generateWeeklyUpdate.isPending}
                onClick={() => generateWeeklyUpdate.mutate()}
              >
                <Sparkles className="mr-1.5 h-3.5 w-3.5" />
                {generateWeeklyUpdate.isPending ? "Generating…" : "Generate Weekly Update"}
              </Button>
              <Link href={`/workspaces/${workspaceId}/chat?project=${overview.data.project.id}`}>
                <Button
                  size="sm"
                  variant="outline"
                  title="Open Chat scoped to this project's documents, brief, and decisions"
                >
                  <MessageSquare className="mr-1.5 h-3.5 w-3.5" /> Resume in Chat
                </Button>
              </Link>
            </div>
          </div>

          {weeklyArtifact ? (
            <div className="space-y-3 rounded-xl border border-accent/40 bg-accent/5 p-4 text-[12px]">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span>
                  <strong>{weeklyArtifact.title}</strong> · v{weeklyArtifact.current_version} ·{" "}
                  <Badge>{weeklyArtifact.status}</Badge>
                </span>
                {weeklyArtifact.status !== "approved" ? (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => approveArtifact.mutate(weeklyArtifact.id)}
                  >
                    Approve Artifact
                  </Button>
                ) : null}
              </div>
              {weeklyMarkdown ? (
                <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg border border-border bg-background/80 p-3 font-sans text-[12px] leading-relaxed text-foreground">
                  {weeklyMarkdown}
                </pre>
              ) : null}
            </div>
          ) : null}

          <section className="grid gap-4 md:grid-cols-2">
            <ProjectBriefCard
              approvedBrief={overview.data.approved_brief}
              draftBrief={overview.data.draft_brief}
              onSaveBrief={(summary, approve) => createBrief.mutate({ summary, approve })}
              onApproveBrief={(briefId) => approveBrief.mutate(briefId)}
            />
            <ProjectTasksCard
              tasks={overview.data.tasks}
              onCreateTask={(title) => createTask.mutate(title)}
              onUpdateState={(taskId, version, state) =>
                updateTaskState.mutate({ taskId, version, state })
              }
            />
          </section>

          <ProjectDecisionsCard
            decisions={overview.data.decisions}
            onCreateDecision={(kind, title, content) =>
              createDecision.mutate({ kind, title, content })
            }
            onApproveDecision={(id, version) =>
              approveDecision.mutate({ id, version })
            }
          />

          <section className="rounded-xl border border-border bg-card p-4">
            <h3 className="mb-2 text-[13px] font-semibold">Revision History</h3>
            <div className="flex flex-col gap-1.5 text-[12px]">
              {revisions.data?.length ? (
                revisions.data.slice(0, 12).map((rev) => (
                  <div
                    key={rev.id}
                    className="flex items-center justify-between border-b border-border/60 py-1.5 last:border-none"
                  >
                    <span>
                      <span className="font-mono text-[11px]">{rev.entity_type}</span> ·{" "}
                      {rev.action} (v{rev.version}, {rev.origin})
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      {new Date(rev.created_at).toLocaleString()}
                    </span>
                  </div>
                ))
              ) : (
                <p className="text-[12px] text-muted-foreground">No revisions yet.</p>
              )}
            </div>
          </section>
        </>
      ) : (
        <p className="text-[13px] text-muted-foreground">Project not found.</p>
      )}
    </div>
  );
}
