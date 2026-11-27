"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "./ui/dialog";
import { Input } from "./ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import { projectsApi, type Project } from "../lib/api/projects";

type CreateProjectDialogProps = {
  workspaceId: string;
  onCreated?: (project: Project) => void;
  size?: "default" | "sm" | "lg" | "icon";
  variant?: "default" | "outline" | "ghost";
  label?: string;
};

export function CreateProjectDialog({
  workspaceId,
  onCreated,
  size = "sm",
  variant = "default",
  label = "Create Project",
}: CreateProjectDialogProps) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<"workspace" | "private">("workspace");

  const createProject = useMutation({
    mutationFn: () =>
      projectsApi.create(workspaceId, {
        name: name.trim(),
        description: description.trim() || undefined,
        visibility,
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["projects", workspaceId] });
      setName("");
      setDescription("");
      setVisibility("workspace");
      setOpen(false);
      onCreated?.(created);
      toast.success("Project created");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button type="button" size={size} variant={variant}>
          <Plus className="mr-1.5 h-3.5 w-3.5" />
          {label}
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogTitle className="text-base font-semibold">Create Project</DialogTitle>
        <DialogDescription className="mt-1 text-[12px] text-muted-foreground">
          Organize scoped documents, approved briefs, decisions, constraints, and tasks.
        </DialogDescription>
        <form
          className="mt-4 flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) createProject.mutate();
          }}
        >
          <div className="flex flex-col gap-1.5">
            <label htmlFor="create-project-name" className="text-[12px] font-medium">
              Project name
            </label>
            <Input
              id="create-project-name"
              placeholder="e.g. Q4 Security Audit"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={120}
              required
              autoFocus
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="create-project-desc" className="text-[12px] font-medium">
              Description <span className="text-muted-foreground">(optional)</span>
            </label>
            <textarea
              id="create-project-desc"
              rows={3}
              placeholder="What is this project about?"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={1000}
              className="w-full rounded-[6px] border border-border bg-background px-3 py-2 text-[13px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label className="text-[12px] font-medium">Visibility</label>
            <Select
              value={visibility}
              onValueChange={(value) => setVisibility(value as "workspace" | "private")}
            >
              <SelectTrigger aria-label="Project visibility">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="workspace">Workspace (shared with members)</SelectItem>
                <SelectItem value="private">Private (only you)</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="mt-2 flex items-center justify-end gap-2">
            <DialogClose asChild>
              <Button type="button" variant="outline" size="sm">
                Cancel
              </Button>
            </DialogClose>
            <Button
              type="submit"
              size="sm"
              disabled={!name.trim() || createProject.isPending}
            >
              {createProject.isPending ? "Creating…" : "Create Project"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
