"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FolderKanban, MessageSquare, Plus, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "../../../../components/ui/badge";
import { Button } from "../../../../components/ui/button";
import { Input } from "../../../../components/ui/input";
import { authFetch } from "../../../../lib/auth-client";
import { projectsApi, type ProjectTask } from "../../../../lib/api/projects";

export default function ProjectsPage() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [briefText, setBriefText] = useState("");
  const [decisionTitle, setDecisionTitle] = useState("");
  const [decisionContent, setDecisionContent] = useState("");
  const [decisionKind, setDecisionKind] = useState<"decision" | "constraint" | "open_question">("decision");
  const [taskTitle, setTaskTitle] = useState("");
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

  const createProject = useMutation({
    mutationFn: () =>
      projectsApi.create(workspaceId, {
        name: newName.trim(),
        description: newDesc.trim() || undefined,
      }),
    onSuccess: (created) => {
      setNewName("");
      setNewDesc("");
      setSelectedId(created.id);
      invalidate();
      toast.success("Project created");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const createBrief = useMutation({
    mutationFn: (approve: boolean) =>
      projectsApi.createBrief(workspaceId, activeId!, { summary: briefText.trim(), approve }),
    onSuccess: () => {
      setBriefText("");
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
    mutationFn: () =>
      projectsApi.createDecision(workspaceId, activeId!, {
        kind: decisionKind,
        title: decisionTitle.trim(),
        content: decisionContent.trim(),
        approve: decisionKind !== "open_question",
      }),
    onSuccess: () => {
      setDecisionTitle("");
      setDecisionContent("");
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
    mutationFn: () =>
      projectsApi.createTask(workspaceId, activeId!, { title: taskTitle.trim() }),
    onSuccess: () => {
      setTaskTitle("");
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
    onSuccess: () => {
      invalidate();
    },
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
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (newName.trim()) createProject.mutate();
          }}
        >
          <Input
            placeholder="New project name"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            className="h-9 w-48"
          />
          <Input
            placeholder="Short description (optional)"
            value={newDesc}
            onChange={(e) => setNewDesc(e.target.value)}
            className="h-9 w-56"
          />
          <Button type="submit" size="sm" disabled={!newName.trim() || createProject.isPending}>
            <Plus className="mr-1 h-4 w-4" /> Create
          </Button>
        </form>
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
              <div className="rounded-xl border border-border bg-card p-4">
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="flex items-center gap-1.5 text-[13px] font-semibold">
                    <ShieldCheck className="h-4 w-4 text-emerald-500" />
                    Last Approved Brief
                  </h3>
                  {overview.data.approved_brief ? (
                    <Badge>v{overview.data.approved_brief.version}</Badge>
                  ) : null}
                </div>
                {overview.data.approved_brief ? (
                  <p className="whitespace-pre-wrap text-[13px] leading-relaxed">
                    {overview.data.approved_brief.summary}
                  </p>
                ) : (
                  <p className="text-[12px] text-muted-foreground">
                    No approved brief yet. Drafts and machine suggestions are kept separate until approved.
                  </p>
                )}

                {overview.data.draft_brief ? (
                  <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
                    <div className="mb-1 flex items-center justify-between">
                      <span className="text-[11px] font-medium text-amber-600 dark:text-amber-400">
                        Pending Draft (v{overview.data.draft_brief.version} · {overview.data.draft_brief.origin})
                      </span>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 text-[11px]"
                        onClick={() => approveBrief.mutate(overview.data!.draft_brief!.id)}
                      >
                        Approve
                      </Button>
                    </div>
                    <p className="text-[12px] text-muted-foreground">
                      {overview.data.draft_brief.summary}
                    </p>
                  </div>
                ) : null}

                <div className="mt-3 flex flex-col gap-2">
                  <Input
                    placeholder="Write updated project brief..."
                    value={briefText}
                    onChange={(e) => setBriefText(e.target.value)}
                  />
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!briefText.trim()}
                      onClick={() => createBrief.mutate(false)}
                    >
                      Save Draft
                    </Button>
                    <Button
                      size="sm"
                      disabled={!briefText.trim()}
                      onClick={() => createBrief.mutate(true)}
                    >
                      Save &amp; Approve
                    </Button>
                  </div>
                </div>
              </div>

              <div className="rounded-xl border border-border bg-card p-4">
                <h3 className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold">
                  <CheckCircle2 className="h-4 w-4 text-accent" />
                  Outstanding Tasks
                </h3>
                <div className="flex flex-col gap-2">
                  {overview.data.tasks.map((task) => (
                    <div
                      key={task.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-[12px]"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-medium">{task.title}</p>
                        <p className="text-[11px] text-muted-foreground">
                          {task.origin === "machine_suggestion" && !task.approved_by
                            ? "Suggested (unapproved)"
                            : "Approved"}{" "}
                          · v{task.version}
                        </p>
                      </div>
                      <select
                        aria-label={`State for ${task.title}`}
                        className="h-7 rounded border border-border bg-background px-2 text-[11px]"
                        value={task.state}
                        onChange={(e) =>
                          updateTaskState.mutate({
                            taskId: task.id,
                            version: task.version,
                            state: e.target.value as ProjectTask["state"],
                          })
                        }
                      >
                        <option value="open">open</option>
                        <option value="in_progress">in_progress</option>
                        <option value="blocked">blocked</option>
                        <option value="done">done</option>
                        <option value="cancelled">cancelled</option>
                      </select>
                    </div>
                  ))}
                  {!overview.data.tasks.length ? (
                    <p className="text-[12px] text-muted-foreground">No tasks yet.</p>
                  ) : null}
                </div>
                <form
                  className="mt-3 flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (taskTitle.trim()) createTask.mutate();
                  }}
                >
                  <Input
                    placeholder="Add task or commitment..."
                    value={taskTitle}
                    onChange={(e) => setTaskTitle(e.target.value)}
                    className="h-8 text-[12px]"
                  />
                  <Button type="submit" size="sm" disabled={!taskTitle.trim()}>
                    Add
                  </Button>
                </form>
              </div>
            </section>

            <section className="rounded-xl border border-border bg-card p-4">
              <h3 className="mb-3 text-[13px] font-semibold">
                Decisions, Constraints &amp; Open Questions
              </h3>
              <div className="grid gap-2 md:grid-cols-2">
                {overview.data.decisions.map((item) => (
                  <div
                    key={item.id}
                    className="flex flex-col justify-between rounded-lg border border-border p-3 text-[12px]"
                  >
                    <div>
                      <div className="mb-1 flex items-center justify-between gap-2">
                        <Badge>{item.kind}</Badge>
                        <span className="text-[11px] text-muted-foreground">
                          {item.status} · v{item.version}
                        </span>
                      </div>
                      <p className="font-medium">{item.title}</p>
                      <p className="mt-1 text-muted-foreground">{item.content}</p>
                    </div>
                    {item.status === "proposed" ? (
                      <Button
                        size="sm"
                        variant="outline"
                        className="mt-2 h-7 self-start text-[11px]"
                        onClick={() =>
                          approveDecision.mutate({ id: item.id, version: item.version })
                        }
                      >
                        Approve
                      </Button>
                    ) : null}
                  </div>
                ))}
              </div>
              <form
                className="mt-3 flex flex-wrap gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (decisionTitle.trim() && decisionContent.trim()) createDecision.mutate();
                }}
              >
                <select
                  aria-label="Entry kind"
                  className="h-9 rounded-md border border-border bg-background px-2 text-[12px]"
                  value={decisionKind}
                  onChange={(e) =>
                    setDecisionKind(
                      e.target.value as "decision" | "constraint" | "open_question",
                    )
                  }
                >
                  <option value="decision">decision</option>
                  <option value="constraint">constraint</option>
                  <option value="open_question">open_question</option>
                </select>
                <Input
                  placeholder="Title"
                  value={decisionTitle}
                  onChange={(e) => setDecisionTitle(e.target.value)}
                  className="h-9 w-48"
                />
                <Input
                  placeholder="Details"
                  value={decisionContent}
                  onChange={(e) => setDecisionContent(e.target.value)}
                  className="h-9 flex-1"
                />
                <Button
                  type="submit"
                  size="sm"
                  disabled={!decisionTitle.trim() || !decisionContent.trim()}
                >
                  Record
                </Button>
              </form>
            </section>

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
                {!revisions.data?.length ? (
                  <p className="text-muted-foreground">No revisions recorded yet.</p>
                ) : null}
              </div>
            </section>
          </div>
        ) : null}
      </div>
    </div>
  );
}
