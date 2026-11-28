"use client";

import { useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import type { ProjectDecision, ProjectTask } from "../../lib/api/projects";

export function ProjectTasksCard({
  tasks,
  onCreateTask,
  onUpdateState,
}: {
  tasks: ProjectTask[];
  onCreateTask: (title: string) => void;
  onUpdateState: (taskId: string, version: number, state: ProjectTask["state"]) => void;
}) {
  const [taskTitle, setTaskTitle] = useState("");

  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <h3 className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold">
        <CheckCircle2 className="h-4 w-4 text-accent" />
        Outstanding Tasks
      </h3>
      <div className="flex flex-col gap-2">
        {tasks.map((task) => (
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
            <Select
              value={task.state}
              onValueChange={(value) =>
                onUpdateState(task.id, task.version, value as ProjectTask["state"])
              }
            >
              <SelectTrigger
                aria-label={`State for ${task.title}`}
                className="h-7 w-32 text-[11px]"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="open">open</SelectItem>
                <SelectItem value="in_progress">in_progress</SelectItem>
                <SelectItem value="blocked">blocked</SelectItem>
                <SelectItem value="done">done</SelectItem>
                <SelectItem value="cancelled">cancelled</SelectItem>
              </SelectContent>
            </Select>
          </div>
        ))}
        {!tasks.length ? (
          <p className="text-[12px] text-muted-foreground">No tasks yet.</p>
        ) : null}
      </div>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (taskTitle.trim()) {
            onCreateTask(taskTitle.trim());
            setTaskTitle("");
          }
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
  );
}

export function ProjectDecisionsCard({
  decisions,
  onCreateDecision,
  onApproveDecision,
}: {
  decisions: ProjectDecision[];
  onCreateDecision: (
    kind: "decision" | "constraint" | "open_question",
    title: string,
    content: string,
  ) => void;
  onApproveDecision: (id: string, version: number) => void;
}) {
  const [decisionTitle, setDecisionTitle] = useState("");
  const [decisionContent, setDecisionContent] = useState("");
  const [decisionKind, setDecisionKind] = useState<
    "decision" | "constraint" | "open_question"
  >("decision");

  return (
    <section className="rounded-xl border border-border bg-card p-4">
      <div className="mb-3">
        <h3 className="text-[13px] font-semibold">
          Decisions, Constraints &amp; Open Questions
        </h3>
        <p className="mt-0.5 text-[11px] text-muted-foreground">
          Approved decisions and constraints are injected into this project&apos;s chat prompt so answers stay aligned with your agreed rules.
        </p>
      </div>
      <div className="grid gap-2 md:grid-cols-2">
        {decisions.map((item) => (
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
                onClick={() => onApproveDecision(item.id, item.version)}
              >
                Approve
              </Button>
            ) : null}
          </div>
        ))}
      </div>
      <form
        className="mt-3 flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (decisionTitle.trim() && decisionContent.trim()) {
            onCreateDecision(
              decisionKind,
              decisionTitle.trim(),
              decisionContent.trim(),
            );
            setDecisionTitle("");
            setDecisionContent("");
          }
        }}
      >
        <Select
          value={decisionKind}
          onValueChange={(value) =>
            setDecisionKind(value as "decision" | "constraint" | "open_question")
          }
        >
          <SelectTrigger aria-label="Entry kind" className="h-9 w-40 text-[12px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="decision">decision</SelectItem>
            <SelectItem value="constraint">constraint</SelectItem>
            <SelectItem value="open_question">open_question</SelectItem>
          </SelectContent>
        </Select>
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
  );
}
