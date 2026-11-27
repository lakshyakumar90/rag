"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  BookOpenText,
  Brain,
  Check,
  CheckCircle2,
  FileText,
  Layers3,
  LayoutGrid,
  LogOut,
  MessageSquareText,
  Moon,
  Plus,
  Settings2,
  Sun,
  Users,
} from "lucide-react";
import { useTheme } from "next-themes";
import { AuthGuard } from "../../components/auth-guard";
import { BrandMark, BrandName } from "../../components/brand";
import { MobileTabBar } from "../../components/mobile-tab-bar";
import { IconTile, type TileTone } from "../../components/ui/icon-tile";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { RowSkeleton } from "../../components/ui/skeleton";
import { api, type Workspace } from "../../lib/api/client";
import { useAuth } from "../../lib/auth/auth-provider";

const CARD_TONES: TileTone[] = ["blue", "violet", "amber", "green", "rose"];

function WorkspaceCard({ workspace, index }: { workspace: Workspace; index: number }) {
  const tone = CARD_TONES[index % CARD_TONES.length]!;
  return (
    <Link
      href={`/workspaces/${workspace.id}/documents`}
      className="group panel flex flex-col gap-4 p-5 transition-all hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-panel"
    >
      <div className="flex items-start justify-between gap-3">
        <IconTile icon={Layers3} tone={tone} size="lg" />
        <ArrowUpRight
          size={17}
          className="text-muted-foreground transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-accent"
          aria-hidden="true"
        />
      </div>
      <div className="min-w-0">
        <p className="truncate text-[15px] font-semibold tracking-[-0.02em]">{workspace.name}</p>
        <p className="mt-1 truncate font-mono text-[11px] text-muted-foreground">/{workspace.slug}</p>
      </div>
      <div className="flex items-center justify-between border-t border-border pt-3">
        <span className="rounded-full bg-muted px-2.5 py-1 text-[11px] font-medium capitalize text-muted-foreground">
          {workspace.my_role}
        </span>
        <span className="text-[11px] font-medium text-accent">Open workspace</span>
      </div>
    </Link>
  );
}

function Dashboard() {
  const { user, logout } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();
  const queryClient = useQueryClient();
  const nameRef = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const { data: workspaces, isLoading } = useQuery({
    queryKey: ["workspaces"],
    queryFn: api.listWorkspaces,
  });
  const { data: onboarding } = useQuery({
    queryKey: ["onboarding", workspaces?.map((item) => item.id).join(",")],
    queryFn: async () => {
      const ids = (workspaces ?? []).map((item) => item.id);
      const [docPages, conversations] = await Promise.all([
        Promise.all(ids.map((id) => api.documents(id))),
        Promise.all(ids.map((id) => api.conversations(id))),
      ]);
      return {
        hasDocuments: docPages.some((page) => page.items.length > 0),
        hasConversations: conversations.some((items) => items.length > 0),
      };
    },
    enabled: Boolean(workspaces?.length),
  });
  const create = useMutation({
    mutationFn: () => api.createWorkspace({ name, slug }),
    onSuccess: () => {
      setName("");
      setSlug("");
      queryClient.invalidateQueries({ queryKey: ["workspaces"] });
    },
  });

  const count = workspaces?.length ?? 0;
  const owned = workspaces?.filter((workspace) => workspace.my_role === "owner").length ?? 0;
  const shared = count - owned;
  const workspaceHref = (page: string) =>
    workspaces?.[0] ? `/workspaces/${workspaces[0].id}/${page}` : "#workspaces";
  const firstName = (user?.email ?? "").split("@")[0]?.replace(/[._-]+/g, " ") ?? "";

  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-20 border-b border-border bg-surface/90 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-[80rem] items-center gap-3 px-4 sm:px-6 lg:px-8">
          <Link href="/" className="flex items-center gap-2.5">
            <BrandMark />
            <BrandName className="hidden sm:inline" />
          </Link>
          <span className="hidden h-5 w-px bg-border sm:block" />
          <span className="text-[12px] text-muted-foreground">Workspaces</span>
          <div className="ml-auto flex items-center gap-1.5">
            <Button
              variant="ghost"
              size="icon"
              aria-label="Toggle theme"
              onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
            >
              {resolvedTheme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => void logout()}>
              <LogOut size={15} /> <span className="hidden sm:inline">Sign out</span>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[80rem] px-4 pb-24 pt-8 sm:px-6 sm:pt-10 lg:px-8 lg:pb-16">
        <section className="panel p-6 sm:p-8">
          <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
            <div className="max-w-2xl">
              <h1 className="text-balance text-[28px] font-semibold leading-tight tracking-[-0.035em] sm:text-[36px]">
                {firstName ? `Welcome back, ${firstName}.` : "Welcome back."}
              </h1>
              <p className="mt-2 text-[13px] leading-6 text-muted-foreground sm:text-[14px]">
                Every answer in this workspace is grounded in a real document and
                opens straight to the chunk it came from.
              </p>
            </div>
            <Button
              size="lg"
              className="w-fit gap-2"
              onClick={() => nameRef.current?.focus()}
            >
              <Plus size={16} /> New workspace
            </Button>
          </div>
        </section>

        <section aria-label="Workspace summary" className="mt-5 grid gap-3 sm:grid-cols-3">
          <SummaryTile tone="blue" icon={Layers3} value={count} label="Workspaces" />
          <SummaryTile tone="green" icon={Check} value={owned} label="You own" />
          <SummaryTile tone="violet" icon={BookOpenText} value={shared} label="Shared with you" />
        </section>

        <div className="mt-8 grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
          <section className="min-w-0">
            <div className="mb-4 flex items-end justify-between gap-3">
              <div>
                <h2 className="text-[18px] font-semibold tracking-[-0.03em]">Your workspaces</h2>
                <p className="mt-1 text-[12px] text-muted-foreground">
                  Documents stay scoped to the workspace you open.
                </p>
              </div>
              <span className="tabular rounded-full border border-border bg-surface px-2.5 py-1 text-[11px] text-muted-foreground">
                {count}
              </span>
            </div>

            <form
              className="panel mb-4 flex flex-col gap-2 p-3 sm:flex-row"
              onSubmit={(event) => {
                event.preventDefault();
                create.mutate();
              }}
            >
              <Input
                ref={nameRef}
                aria-label="Workspace name"
                placeholder="Workspace name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
                className="h-10 flex-1"
              />
              <Input
                aria-label="Workspace slug"
                placeholder="slug"
                value={slug}
                onChange={(event) => setSlug(event.target.value)}
                required
                className="h-10 font-mono text-[12px] sm:max-w-[160px]"
              />
              <Button type="submit" size="lg" className="h-10 gap-1.5" disabled={create.isPending}>
                {create.isPending ? "Creating…" : "Create"}
                <ArrowRight size={15} />
              </Button>
            </form>

            {isLoading ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <RowSkeleton lines={2} />
                <RowSkeleton lines={2} />
              </div>
            ) : null}

            {!isLoading && !count ? (
              <div className="panel flex flex-col items-center gap-4 px-6 py-14 text-center">
                <IconTile icon={Layers3} tone="blue" size="lg" />
                <div>
                  <p className="text-[14px] font-semibold">No workspaces yet</p>
                  <p className="mx-auto mt-1.5 max-w-sm text-[12px] leading-5 text-muted-foreground">
                    Create one above, then upload a document to make it searchable.
                  </p>
                </div>
              </div>
            ) : null}

            <div className="grid gap-3 sm:grid-cols-2">
              {workspaces?.map((workspace, index) => (
                <WorkspaceCard key={workspace.id} workspace={workspace} index={index} />
              ))}
            </div>
          </section>

          <aside className="space-y-4">
            <div className="panel p-5">
              <h2 className="text-[14px] font-semibold">Get started</h2>
              <ol className="mt-4 space-y-4">
                <Step number="1" title="Create a workspace" done={count > 0} />
                <Step
                  number="2"
                  title="Upload a document"
                  done={Boolean(onboarding?.hasDocuments)}
                  href={workspaces?.[0] ? `/workspaces/${workspaces[0].id}/documents` : undefined}
                />
                <Step
                  number="3"
                  title="Ask a grounded question"
                  done={Boolean(onboarding?.hasConversations)}
                  href={workspaces?.[0] ? `/workspaces/${workspaces[0].id}/chat` : undefined}
                />
              </ol>
            </div>
            <div className="soft-panel p-5">
              <IconTile icon={MessageSquareText} tone="amber" size="md" />
              <p className="mt-3 text-[13px] font-semibold">Citations, not guesses</p>
              <p className="mt-1.5 text-[12px] leading-5 text-muted-foreground">
                When retrieval finds no evidence, the answer says so instead of inventing one.
              </p>
              <Link
                href="/docs"
                className="mt-3 inline-flex items-center gap-1 text-[12px] font-medium text-accent hover:underline"
              >
                Read the docs <ArrowUpRight size={13} />
              </Link>
            </div>
          </aside>
        </div>
      </main>

      <MobileTabBar
        items={[
          { href: "/dashboard", label: "Home", icon: LayoutGrid, active: true },
          { href: workspaceHref("documents"), label: "Documents", icon: FileText },
          { href: workspaceHref("chat"), label: "Chat", icon: MessageSquareText },
          { href: workspaceHref("evals"), label: "Evals", icon: CheckCircle2 },
        ]}
        more={[
          { href: workspaceHref("memory"), label: "Memory", icon: Brain },
          { href: workspaceHref("usage"), label: "Usage", icon: BarChart3 },
          { href: workspaceHref("members"), label: "Members", icon: Users },
          { href: workspaceHref("settings"), label: "Settings", icon: Settings2 },
        ]}
      />
    </div>
  );
}

function SummaryTile({
  tone,
  icon,
  value,
  label,
}: {
  tone: TileTone;
  icon: React.ComponentProps<typeof IconTile>["icon"];
  value: number;
  label: string;
}) {
  return (
    <div className="panel flex items-center gap-4 p-4">
      <IconTile icon={icon} tone={tone} size="md" />
      <div>
        <p className="tabular text-[22px] font-semibold leading-none tracking-[-0.03em]">{value}</p>
        <p className="mt-1.5 text-[12px] text-muted-foreground">{label}</p>
      </div>
    </div>
  );
}

function Step({
  number,
  title,
  done,
  href,
}: {
  number: string;
  title: string;
  done: boolean;
  href?: string;
}) {
  const content = (
    <>
      <span
        className={`tabular grid size-6 shrink-0 place-items-center rounded-full border text-[11px] ${
          done ? "border-accent bg-accent text-accent-foreground" : "border-border text-muted-foreground"
        }`}
      >
        {done ? <Check size={13} /> : number}
      </span>
      <span className={`text-[12px] ${done ? "text-muted-foreground line-through" : "font-medium"}`}>
        {title}
      </span>
    </>
  );
  const className = "flex items-center gap-3 text-left";
  return href ? (
    <Link href={href} className={`${className} hover:text-accent`}>
      {content}
    </Link>
  ) : (
    <div className={className}>{content}</div>
  );
}

export default function DashboardPage() {
  return (
    <AuthGuard>
      <Dashboard />
    </AuthGuard>
  );
}
