import { cn } from "../lib/utils";

/** A page with a cited line — the product's mark, drawn as geometry. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-xl bg-accent text-accent-foreground shadow-[0_4px_12px_-4px_color-mix(in_srgb,var(--accent)_55%,transparent)]",
        className,
      )}
    >
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path
          d="M6.5 3.75h7.25l4.75 4.75v11A1.5 1.5 0 0 1 17 21H6.5A1.5 1.5 0 0 1 5 19.5v-14A1.5 1.5 0 0 1 6.5 3.75Z"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinejoin="round"
        />
        <path d="M13.5 3.9v4.7h4.4" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
        <path d="M8.5 12h6.75M8.5 15.25h4.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
        <circle cx="17.6" cy="16.2" r="2.6" fill="currentColor" />
        <path d="m15.8 18 1.8 1.8 2.2-2.6" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

export function BrandName({ className }: { className?: string }) {
  return (
    <span className={cn("text-[15px] font-semibold tracking-[-0.03em]", className)}>
      RAG <span className="font-normal text-muted-foreground">Workspace</span>
    </span>
  );
}
