"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, FolderKanban } from "lucide-react";
import { CreateProjectDialog } from "../../../../components/create-project-dialog";
import { Badge } from "../../../../components/ui/badge";
import { RowSkeleton } from "../../../../components/ui/skeleton";
import { projectsApi } from "../../../../lib/api/projects";

export default function ProjectsPage() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const router = useRouter();

  const projects = useQuery({
    queryKey: ["projects", workspaceId],
    queryFn: () => projectsApi.list(workspaceId),
  });

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <p className="text-[13px] text-muted-foreground">
          Scoped evidence, approved briefs, decisions, constraints, and tasks.
        </p>
        <CreateProjectDialog
          workspaceId={workspaceId}
          onCreated={(created) =>
            router.push(`/workspaces/${workspaceId}/projects/${created.id}`)
          }
        />
      </div>

      {projects.isLoading ? (
        <RowSkeleton lines={4} />
      ) : projects.data?.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {projects.data.map((project) => (
            <Link
              key={project.id}
              href={`/workspaces/${workspaceId}/projects/${project.id}`}
              className="group flex flex-col justify-between gap-3 rounded-xl border border-border bg-card p-4 transition-colors hover:border-accent/60 hover:bg-muted/30"
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2 text-[14px] font-semibold text-foreground">
                    <FolderKanban className="h-4 w-4 text-accent" />
                    <span className="truncate">{project.name}</span>
                  </span>
                  <Badge>{project.visibility}</Badge>
                </div>
                <p className="line-clamp-2 text-[12px] text-muted-foreground">
                  {project.description || "No description provided."}
                </p>
              </div>
              <div className="flex items-center justify-between border-t border-border/60 pt-2.5 text-[11px] text-muted-foreground">
                <span>
                  {project.status} · v{project.version}
                </span>
                <span className="inline-flex items-center gap-1 font-medium text-foreground group-hover:text-accent">
                  Open <ArrowRight className="h-3 w-3" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-border p-12 text-center">
          <p className="text-[13px] text-muted-foreground">
            No projects yet. Create one to organize briefs, decisions, tasks, and scoped documents.
          </p>
          <CreateProjectDialog
            workspaceId={workspaceId}
            onCreated={(created) =>
              router.push(`/workspaces/${workspaceId}/projects/${created.id}`)
            }
          />
        </div>
      )}
    </div>
  );
}
