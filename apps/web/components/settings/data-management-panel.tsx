"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "../ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "../ui/dialog";
import { api } from "../../lib/api/client";

export function DataManagementPanel({ workspaceId }: { workspaceId: string }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [deleteOpen, setDeleteOpen] = useState(false);

  const exportWorkspace = useMutation({
    mutationFn: () => api.exportWorkspace(workspaceId),
    onSuccess: (data) => {
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
      );
      const link = document.createElement("a");
      link.href = url;
      link.download = `workspace-${workspaceId}.json`;
      link.click();
      URL.revokeObjectURL(url);
      toast.success("Export downloaded");
    },
    onError: () => toast.error("Could not export the workspace"),
  });

  const deleteAccount = useMutation({
    mutationFn: () => api.deleteAccount(),
    onSuccess: async () => {
      setDeleteOpen(false);
      queryClient.clear();
      router.replace("/register");
      toast.success("Account deleted");
    },
    onError: () => toast.error("Could not delete the account"),
  });

  return (
    <>
      <section className="max-w-xl">
        <h2 className="text-[14px] font-semibold">Export</h2>
        <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">
          Download this workspace&apos;s documents, conversations, messages and
          members as JSON. File contents are not included.
        </p>
        <Button
          className="mt-4"
          variant="outline"
          size="sm"
          disabled={exportWorkspace.isPending}
          onClick={() => exportWorkspace.mutate()}
        >
          <Download size={13} /> Export workspace
        </Button>
      </section>

      <section className="mt-10 border-t border-border pt-6">
        <h2 className="text-[14px] font-semibold text-destructive">Danger zone</h2>
        <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">
          Permanently delete your account, workspaces, documents and chat history.
          A redacted audit record is kept. This cannot be undone.
        </p>
        <Button
          className="mt-4"
          variant="outline"
          size="sm"
          data-destructive
          onClick={() => setDeleteOpen(true)}
        >
          <Trash2 size={13} /> Delete account
        </Button>
      </section>

      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent className="p-5">
          <DialogTitle className="text-[14px] font-semibold">
            Delete your account?
          </DialogTitle>
          <DialogDescription className="mt-2 text-[12px] leading-relaxed text-muted-foreground">
            Every workspace you own and all of their data will be removed. This
            action is permanent.
          </DialogDescription>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="outline"
              size="sm"
              data-destructive
              disabled={deleteAccount.isPending}
              onClick={() => deleteAccount.mutate()}
            >
              Delete permanently
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
