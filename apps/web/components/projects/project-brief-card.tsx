"use client";

import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import type { ProjectBrief } from "../../lib/api/projects";

export function ProjectBriefCard({
  approvedBrief,
  draftBrief,
  onSaveBrief,
  onApproveBrief,
}: {
  approvedBrief: ProjectBrief | null;
  draftBrief: ProjectBrief | null;
  onSaveBrief: (summary: string, approve: boolean) => void;
  onApproveBrief: (briefId: string) => void;
}) {
  const [briefText, setBriefText] = useState("");

  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="flex items-center gap-1.5 text-[13px] font-semibold">
          <ShieldCheck className="h-4 w-4 text-emerald-500" />
          Last Approved Brief
        </h3>
        {approvedBrief ? <Badge>v{approvedBrief.version}</Badge> : null}
      </div>
      {approvedBrief ? (
        <p className="text-[13px] leading-relaxed text-foreground">
          {approvedBrief.summary}
        </p>
      ) : (
        <p className="text-[12px] text-muted-foreground">No approved brief yet.</p>
      )}

      {draftBrief ? (
        <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
          <div className="mb-1 flex items-center justify-between">
            <span className="text-[11px] font-medium text-amber-600 dark:text-amber-400">
              Pending Draft (v{draftBrief.version} · {draftBrief.origin})
            </span>
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-[11px]"
              onClick={() => onApproveBrief(draftBrief.id)}
            >
              Approve
            </Button>
          </div>
          <p className="text-[12px] text-muted-foreground">{draftBrief.summary}</p>
        </div>
      ) : null}

      <div className="mt-3 flex flex-col gap-2">
        <Input
          placeholder="Write updated project brief..."
          value={briefText}
          onChange={(e) => setBriefText(e.target.value)}
        />
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            className="min-w-[132px] flex-1 sm:flex-none"
            disabled={!briefText.trim()}
            onClick={() => {
              onSaveBrief(briefText.trim(), false);
              setBriefText("");
            }}
          >
            Save Draft
          </Button>
          <Button
            size="sm"
            className="min-w-[132px] flex-1 sm:flex-none"
            disabled={!briefText.trim()}
            onClick={() => {
              onSaveBrief(briefText.trim(), true);
              setBriefText("");
            }}
          >
            Save &amp; Approve
          </Button>
        </div>
      </div>
    </div>
  );
}
