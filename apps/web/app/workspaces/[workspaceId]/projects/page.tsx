"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderKanban, MessageSquare } from "lucide-react";
import { toast } from "sonner";
import { CreateProjectDialog } from "../../../../components/create-project-dialog";
import { ProjectBriefCard } from "../../../../components/projects/project-brief-card";
import {
  ProjectDecisionsCard,
  ProjectTasksCard,
} from "../../../../components/projects/project-artifacts-cards";
import { Badge } from "../../../../components/ui/badge";
import { Button } from "../../../../components/ui/button";
import { authFetch } from "../../../../lib/auth-client";
import { projectsApi, type ProjectTask } from "../../../../lib/api/projects";

export default function ProjectsPage() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [weeklyArtifact, setWeeklyArtifact] = useState<{
    id: string;
    title: string;
    status: string;
    current_version: number;
  } | null>(null);

  const projects = useQuery({
    queryKey: ["projects", workspaceId],
    queryFn: () => projectsApi.list(workspaceId),
  });

  const activeId = selectedId ?? projects.data?.[0]?.id ?? null;

  const overview = useQuery({
    queryKey: ["project-overview", workspaceId, activeId],
    queryFn: () => projectsApi.overview(workspaceId, activeId!),
    enabled: Boolean(activeId),
  });

  const revisions = useQuery({
    queryKey: ["project-revisions", workspaceId, activeId],
    queryFn: () => projectsApi.revisions(workspaceId, activeId!),
    enabled: Boolean(activeId),
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["projects", workspaceId] });
    if (activeId) {
      queryClient.invalidateQueries({ queryKey: ["project-overview", workspaceId, activeId] });
      queryClient.invalidateQueries({ queryKey: ["project-revisions", workspaceId, activeId] });
    }
  };

  const createBrief = useMutation({
    mutationFn: ({ summary, approve }: { summary: string; approve: boolean }) =>
      projectsApi.createBrief(workspaceId, activeId!, { summary, approve }),
    onSuccess: () => {
      invalidate();
      toast.success("Brief saved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const approveBrief = useMutation({
    mutationFn: (briefId: string) => projectsApi.approveBrief(workspaceId, activeId!, briefId),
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
      projectsApi.createDecision(workspaceId, activeId!, {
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
      projectsApi.approveDecision(workspaceId, activeId!, id, version),
    onSuccess: () => {
      invalidate();
      toast.success("Approved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const createTask = useMutation({
    mutationFn: (title: string) =>
      projectsApi.createTask(workspaceId, activeId!, { title }),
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
    }) => projectsApi.updateTaskState(workspaceId, activeId!, taskId, version, state),
    onSuccess: () => invalidate(),
    onError: (err: Error) => toast.error(err.message),
  });

  const generateWeeklyUpdate = useMutation({
    mutationFn: async () => {
      const res = await authFetch(
        `/workspaces/${workspaceId}/projects/${activeId!}/workflows/weekly-update`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            idempotency_key: `weekly-${activeId}-${Date.now()}`,
            execute_now: true,
          }),
        },
      );
      if (!res.ok) throw new Error("Failed to generate weekly update");
      return (await res.json()) as {
        artifact: { id: string; title: string; status: string; current_version: number } | null;
      };
    },
    onSuccess: (data) => {
      setWeeklyArtifact(data.artifact);
      toast.success("Weekly update draft generated");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const approveArtifact = useMutation({
    mutationFn: async (artifactId: string) => {
      const res = await authFetch(
        `/workspaces/${workspaceId}/projects/${activeId!}/artifacts/${artifactId}/approve`,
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
      toast.success("Weekly update approved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold">
            <FolderKanban className="h-5 w-5 text-accent" />
            Projects
          </h1>
          <p className="text-[13px] text-muted-foreground">
            Scoped evidence, approved briefs, decisions, constraints, and tasks.
          </p>
        </div>
        <CreateProjectDialog
          workspaceId={workspaceId}
          onCreated={(created) => setSelectedId(created.id)}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
        <aside className="flex flex-col gap-1.5">
          {projects.data?.length ? (
            projects.data.map((project) => (
              <button
                key={project.id}
                type="button"
                onClick={() => setSelectedId(project.id)}
                className={`flex flex-col items-start rounded-lg border px-3 py-2.5 text-left transition ${
                  project.id === activeId
                    ? "border-accent bg-accent/10"
                    : "border-border hover:bg-muted/60"
                }`}
              >
                <span className="text-[13px] font-medium">{project.name}</span>
                <span className="text-[11px] text-muted-foreground">
                  {project.visibility} · v{project.version}
                </span>
              </button>
            ))
          ) : (
            <p className="rounded-lg border border-dashed border-border p-4 text-[12px] text-muted-foreground">
              No projects yet. Create one to organize briefs, decisions, and tasks.
            </p>
          )}
        </aside>

        {overview.data ? (
          <div className="flex flex-col gap-6">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-4">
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
                  disabled={generateWeeklyUpdate.isPending}
                  onClick={() => generateWeeklyUpdate.mutate()}
                >
                  Generate Weekly Update
                </Button>
                <Link href={`/workspaces/${workspaceId}/chat?project=${overview.data.project.id}`}>
                  <Button size="sm" variant="outline">
                    <MessageSquare className="mr-1.5 h-3.5 w-3.5" /> Resume in Chat
                  </Button>
                </Link>
              </div>
            </div>
            {weeklyArtifact ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-accent/40 bg-accent/5 p-3 text-[12px]">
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
                {revisions.data?.slice(0, 12).map((rev) => (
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
                ))}
              </div>
            </section>
          </div>
        ) : (
          <div className="flex items-center justify-center rounded-xl border border-dashed border-border p-12 text-[13px] text-muted-foreground">
            Select or create a project to view its brief, decisions, and tasks.
          </div>
        )}
      </div>
    </div>
  );
}
