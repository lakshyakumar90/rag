import type { LucideIcon } from "lucide-react";
import { cn } from "../../lib/utils";

export type TileTone = "blue" | "violet" | "amber" | "green" | "rose" | "slate" | "accent";

const tones: Record<TileTone, string> = {
  blue: "bg-tile-blue/10 text-tile-blue ring-tile-blue/15",
  violet: "bg-tile-violet/10 text-tile-violet ring-tile-violet/15",
  amber: "bg-tile-amber/10 text-tile-amber ring-tile-amber/15",
  green: "bg-tile-green/10 text-tile-green ring-tile-green/15",
  rose: "bg-tile-rose/10 text-tile-rose ring-tile-rose/15",
  slate: "bg-muted text-muted-foreground ring-border",
  accent: "bg-accent/10 text-accent ring-accent/15",
};

/** A small, consistently sized icon surface used across every screen. */
export function IconTile({
  icon: Icon,
  tone = "blue",
  size = "md",
  className,
}: {
  icon: LucideIcon;
  tone?: TileTone;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  return (
    <span
      className={cn(
        "grid shrink-0 place-items-center rounded-xl ring-1 ring-inset",
        size === "sm" && "size-8 rounded-lg",
        size === "md" && "size-10",
        size === "lg" && "size-12 rounded-2xl",
        tones[tone],
        className,
      )}
    >
      <Icon size={size === "lg" ? 22 : size === "sm" ? 15 : 18} strokeWidth={1.9} aria-hidden="true" />
    </span>
  );
}
