"use client";

import { ThumbsDown, ThumbsUp } from "lucide-react";
import { Button } from "../ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "../ui/dialog";

export function ChatFeedbackDialog({
  open,
  vote,
  comment,
  pending,
  onVoteChange,
  onCommentChange,
  onClose,
  onSubmit,
}: {
  open: boolean;
  vote: "up" | "down";
  comment: string;
  pending: boolean;
  onVoteChange: (vote: "up" | "down") => void;
  onCommentChange: (comment: string) => void;
  onClose: () => void;
  onSubmit: () => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) onClose();
      }}
    >
      <DialogContent className="p-5">
        <DialogTitle className="text-[14px] font-semibold">
          Rate this answer
        </DialogTitle>
        <DialogDescription className="mt-1 text-[12px] text-muted-foreground">
          Optional comment — it helps improve grounded answers.
        </DialogDescription>
        <div className="mt-4 flex gap-2">
          <Button
            type="button"
            size="sm"
            variant={vote === "up" ? "default" : "outline"}
            onClick={() => onVoteChange("up")}
          >
            <ThumbsUp size={13} /> Good
          </Button>
          <Button
            type="button"
            size="sm"
            variant={vote === "down" ? "default" : "outline"}
            onClick={() => onVoteChange("down")}
          >
            <ThumbsDown size={13} /> Bad
          </Button>
        </div>
        <textarea
          value={comment}
          onChange={(event) => onCommentChange(event.target.value)}
          maxLength={1000}
          rows={4}
          aria-label="Feedback comment"
          placeholder="What could be better?"
          className="mt-3 w-full resize-y rounded-[8px] border border-border bg-surface px-3 py-2 text-[13px] placeholder:text-muted-foreground focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/25"
        />
        <div className="mt-4 flex justify-end gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button type="button" size="sm" disabled={pending} onClick={onSubmit}>
            Submit
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
