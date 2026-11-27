import { authFetch } from "../auth-client";

export type Project = {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  description: string | null;
  status: "active" | "archived";
  visibility: "private" | "workspace";
  version: number;
  created_at: string;
  updated_at: string;
};

export type ProjectBrief = {
  id: string;
  project_id: string;
  version: number;
  summary: string;
  status: "draft" | "approved" | "superseded";
  origin: "human" | "machine_suggestion";
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
};

export type ProjectDecision = {
  id: string;
  project_id: string;
  kind: "decision" | "constraint" | "open_question";
  title: string;
  content: string;
  status: "proposed" | "approved" | "superseded" | "resolved" | "rejected";
  origin: "human" | "machine_suggestion";
  version: number;
  approved_by: string | null;
  created_at: string;
  updated_at: string;
};

export type ProjectTask = {
  id: string;
  project_id: string;
  title: string;
  description: string | null;
  state: "open" | "in_progress" | "blocked" | "done" | "cancelled";
  origin: "human" | "machine_suggestion";
  approved_by: string | null;
  version: number;
  due_date: string | null;
  updated_at: string;
};

export type ProjectOverview = {
  project: Project;
  approved_brief: ProjectBrief | null;
  draft_brief: ProjectBrief | null;
  decisions: ProjectDecision[];
  tasks: ProjectTask[];
  visible_document_count: number;
  conversation_count: number;
};

export type ProjectRevision = {
  id: string;
  entity_type: string;
  entity_id: string;
  version: number;
  action: string;
  origin: string;
  snapshot: Record<string, unknown>;
  created_at: string;
};

async function jsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || body.message || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const projectsApi = {
  list: async (workspaceId: string): Promise<Project[]> =>
    jsonOrThrow(await authFetch(`/workspaces/${workspaceId}/projects`)),

  create: async (
    workspaceId: string,
    payload: { name: string; description?: string; visibility?: "private" | "workspace" },
  ): Promise<Project> =>
    jsonOrThrow(
      await authFetch(`/workspaces/${workspaceId}/projects`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    ),

  overview: async (workspaceId: string, projectId: string): Promise<ProjectOverview> =>
    jsonOrThrow(
      await authFetch(`/workspaces/${workspaceId}/projects/${projectId}/overview`),
    ),

  createBrief: async (
    workspaceId: string,
    projectId: string,
    payload: { summary: string; approve?: boolean },
  ): Promise<ProjectBrief> =>
    jsonOrThrow(
      await authFetch(`/workspaces/${workspaceId}/projects/${projectId}/briefs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, origin: "human" }),
      }),
    ),

  approveBrief: async (
    workspaceId: string,
    projectId: string,
    briefId: string,
  ): Promise<ProjectBrief> =>
    jsonOrThrow(
      await authFetch(
        `/workspaces/${workspaceId}/projects/${projectId}/briefs/${briefId}/approve`,
        { method: "POST" },
      ),
    ),

  createDecision: async (
    workspaceId: string,
    projectId: string,
    payload: {
      kind: "decision" | "constraint" | "open_question";
      title: string;
      content: string;
      approve?: boolean;
    },
  ): Promise<ProjectDecision> =>
    jsonOrThrow(
      await authFetch(`/workspaces/${workspaceId}/projects/${projectId}/decisions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, origin: "human" }),
      }),
    ),

  approveDecision: async (
    workspaceId: string,
    projectId: string,
    decisionId: string,
    expectedVersion: number,
  ): Promise<ProjectDecision> =>
    jsonOrThrow(
      await authFetch(
        `/workspaces/${workspaceId}/projects/${projectId}/decisions/${decisionId}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_version: expectedVersion, status: "approved" }),
        },
      ),
    ),

  createTask: async (
    workspaceId: string,
    projectId: string,
    payload: { title: string; description?: string },
  ): Promise<ProjectTask> =>
    jsonOrThrow(
      await authFetch(`/workspaces/${workspaceId}/projects/${projectId}/tasks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, origin: "human" }),
      }),
    ),

  updateTaskState: async (
    workspaceId: string,
    projectId: string,
    taskId: string,
    expectedVersion: number,
    state: ProjectTask["state"],
  ): Promise<ProjectTask> =>
    jsonOrThrow(
      await authFetch(
        `/workspaces/${workspaceId}/projects/${projectId}/tasks/${taskId}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_version: expectedVersion, state }),
        },
      ),
    ),

  revisions: async (workspaceId: string, projectId: string): Promise<ProjectRevision[]> =>
    jsonOrThrow(
      await authFetch(`/workspaces/${workspaceId}/projects/${projectId}/revisions`),
    ),
};
