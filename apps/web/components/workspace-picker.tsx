"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import { api } from "../lib/api/client";

export function WorkspacePicker({ workspaceId }: { workspaceId: string }) {
  const router = useRouter();
  const { data: workspaces } = useQuery({
    queryKey: ["workspaces"],
    queryFn: api.listWorkspaces,
  });

  return (
    <Select
      value={workspaceId}
      onValueChange={(nextId) => router.push(`/workspaces/${nextId}/documents`)}
    >
      <SelectTrigger aria-label="Workspace" className="w-52">
        <SelectValue placeholder="Select workspace" />
      </SelectTrigger>
      <SelectContent>
        {workspaces?.map((workspace) => (
          <SelectItem key={workspace.id} value={workspace.id}>
            {workspace.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
