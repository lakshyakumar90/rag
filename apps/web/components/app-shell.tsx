"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import {
  BarChart3,
  Brain,
  CheckCircle2,
  ChevronDown,
  FileText,
  FolderKanban,
  LayoutGrid,
  MessageSquare,
  Moon,
  Search,
  Settings2,
  Sun,
  Users,
} from "lucide-react";
import { useTheme } from "next-themes";
import { api, type Workspace } from "../lib/api/client";
import { useAuth } from "../lib/auth/auth-provider";
import { cn } from "../lib/utils";
import { BrandMark, BrandName } from "./brand";
import { MobileTabBar } from "./mobile-tab-bar";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "./ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";

const NAV = [
  { href: "projects", label: "Projects", icon: FolderKanban, group: "Workspace" },
  { href: "documents", label: "Documents", icon: FileText, group: "Workspace" },
  { href: "chat", label: "Chat", icon: MessageSquare, group: "Workspace" },
  { href: "evals", label: "Evals", icon: CheckCircle2, group: "Insights" },
  { href: "memory", label: "Memory", icon: Brain, group: "Insights" },
  { href: "usage", label: "Usage", icon: BarChart3, group: "Insights" },
  { href: "members", label: "Members", icon: Users, group: "Manage" },
  { href: "settings", label: "Settings", icon: Settings2, group: "Manage" },
] as const;

const GROUPS = ["Workspace", "Insights", "Manage"] as const;
const MOBILE_NAV = NAV.slice(0, 4);
const MOBILE_MORE = NAV.slice(4);

function WorkspaceSelect({ workspaceId }: { workspaceId: string }) {
  const router = useRouter();
  const { data } = useQuery({ queryKey: ["workspaces"], queryFn: api.listWorkspaces });
  return (
    <Select
      value={workspaceId}
      onValueChange={(value) => router.push(`/workspaces/${value}/documents`)}
    >
      <SelectTrigger className="h-10 w-full rounded-[10px] border-border bg-background/70 px-3 text-[12px] font-medium">
        <SelectValue placeholder="Workspace" />
      </SelectTrigger>
      <SelectContent>
        {data?.map((workspace: Workspace) => (
          <SelectItem key={workspace.id} value={workspace.id}>
            {workspace.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className="flex w-full items-center gap-2.5 rounded-[11px] p-2 text-left transition-colors hover:bg-muted">
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-accent/12 text-[11px] font-semibold text-accent">
            {(user?.email ?? "?").slice(0, 1).toUpperCase()}
          </span>
          <span className="min-w-0 flex-1 truncate text-[12px] font-medium">{user?.email ?? "Account"}</span>
          <ChevronDown size={14} className="text-muted-foreground" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuItem onSelect={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
          {mounted && resolvedTheme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
          {mounted && resolvedTheme === "dark" ? "Light theme" : "Dark theme"}
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => void logout()}>Sign out</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function CommandPalette({
  workspaceId,
  open,
  onOpenChange,
}: {
  workspaceId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(query.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [query]);

  const results = useQuery({
    queryKey: ["workspace-search", workspaceId, debounced],
    queryFn: () => api.search(workspaceId, debounced),
    enabled: open && debounced.length >= 2,
    staleTime: 30_000,
    retry: false,
  });

  function go(path: string) {
    router.push(path);
    onOpenChange(false);
    setQuery("");
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent side="top" className="p-0">
        <DialogTitle className="sr-only">Workspace search</DialogTitle>
        <DialogDescription className="sr-only">
          Search documents or navigate the workspace
        </DialogDescription>
        <Command className="rounded-[16px]" loop>
          <div className="flex items-center gap-2 border-b border-border pl-4 pr-14">
            <Search size={16} className="text-muted-foreground" />
            <Command.Input
              autoFocus
              value={query}
              onValueChange={setQuery}
              placeholder="Search documents or go to…"
              aria-label="Search workspace documents and pages"
              className="h-12 min-w-0 flex-1 bg-transparent text-[13px] outline-none placeholder:text-muted-foreground"
            />
          </div>
          <Command.List className="max-h-[min(24rem,calc(100dvh-9rem))] overflow-y-auto overscroll-contain p-2">
            <Command.Empty className="px-3 py-6 text-center text-[13px] text-muted-foreground">
              No results
            </Command.Empty>
            <Command.Group heading="Pages">
              {NAV.map((item) => (
                <Command.Item
                  key={item.href}
                  value={`page ${item.label}`}
                  onSelect={() => go(`/workspaces/${workspaceId}/${item.href}`)}
                  className="flex cursor-default items-center gap-2 rounded-[8px] px-3 py-2 text-[13px] data-[selected=true]:bg-muted"
                >
                  <item.icon size={16} className="text-muted-foreground" />
                  {item.label}
                </Command.Item>
              ))}
              <Command.Item
                value="Dashboard"
                onSelect={() => go("/dashboard")}
                className="flex cursor-default items-center gap-2 rounded-[8px] px-3 py-2 text-[13px] data-[selected=true]:bg-muted"
              >
                <LayoutGrid size={16} className="text-muted-foreground" />
                Dashboard
              </Command.Item>
            </Command.Group>
            {debounced.length >= 2 ? (
              <Command.Group heading="Documents">
                {results.isFetching ? (
                  <p className="px-3 py-2 text-[11px] text-muted-foreground">Searching…</p>
                ) : null}
                {(results.data?.items ?? []).map((item) => (
                  <Command.Item
                    key={item.chunk_id}
                    value={`document ${item.filename} ${item.text}`}
                    onSelect={() =>
                      go(`/workspaces/${workspaceId}/chat?q=${encodeURIComponent(debounced)}`)
                    }
                    className="flex cursor-default flex-col items-start gap-0.5 rounded-[8px] px-3 py-2 text-[13px] data-[selected=true]:bg-muted"
                  >
                    <span className="max-w-full truncate font-medium">{item.filename}</span>
                    <span className="max-w-full truncate text-[11px] text-muted-foreground">
                      {item.text}
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            ) : null}
          </Command.List>
        </Command>
      </DialogContent>
    </Dialog>
  );
}

export function AppShell({
  workspaceId,
  title,
  description,
  fillViewport = false,
  children,
}: {
  workspaceId: string;
  title: string;
  description?: string;
  fillViewport?: boolean;
  children: React.ReactNode;
}) {
  const params = useParams<{ workspaceId: string }>();
  const pathname = usePathname();
  const active = params.workspaceId;
  const current = workspaceId || active;
  const isActive = (href: string) => pathname.startsWith(href);
  const [commandOpen, setCommandOpen] = useState(false);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen((value) => !value);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  return (
    <div className="min-h-dvh">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[248px] flex-col border-r border-border bg-surface lg:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-border px-4">
          <BrandMark className="size-8 rounded-[10px]" />
          <BrandName />
        </div>
        <div className="px-3 py-4">
          <p className="mb-2 px-1 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
            Current workspace
          </p>
          <WorkspaceSelect workspaceId={current} />
        </div>
        <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label="Workspace navigation">
          {GROUPS.map((group) => (
            <div key={group} className="mb-5">
              <p className="mb-1.5 px-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                {group}
              </p>
              <div className="space-y-0.5">
                {NAV.filter((item) => item.group === group).map((item) => {
                  const href = `/workspaces/${current}/${item.href}`;
                  const activeItem = isActive(href);
                  return (
                    <Link
                      key={item.href}
                      href={href}
                      className={cn(
                        "flex h-9 items-center gap-2.5 rounded-[9px] px-3 text-[13px] transition-colors",
                        activeItem
                          ? "bg-accent/10 font-medium text-accent"
                          : "text-muted-foreground hover:bg-muted hover:text-foreground",
                      )}
                    >
                      <item.icon size={16} strokeWidth={activeItem ? 2.1 : 1.8} />
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>
        <div className="border-t border-border p-3">
          <Link
            href="/dashboard"
            className={cn(
              "mb-1 flex h-9 items-center gap-2.5 rounded-[9px] px-3 text-[13px] transition-colors",
              pathname === "/dashboard"
                ? "bg-accent/10 font-medium text-accent"
                : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )}
          >
            <LayoutGrid size={16} /> Dashboard
          </Link>
          <UserMenu />
        </div>
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-border bg-surface/95 px-3 backdrop-blur-xl lg:hidden">
        <BrandMark className="size-8 rounded-[10px]" />
        <div className="ml-auto w-[min(15rem,55vw)]">
          <WorkspaceSelect workspaceId={current} />
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Open workspace search"
          onClick={() => setCommandOpen(true)}
        >
          <Search size={17} />
        </Button>
      </header>

      <main
        className={cn(
          "lg:ml-[248px]",
          fillViewport
            ? "flex h-[calc(100dvh-3.5rem)] min-h-0 flex-col pb-[4.75rem] lg:h-dvh lg:pb-3"
            : "px-4 pb-24 pt-6 lg:px-8 lg:pb-10 lg:pt-8",
        )}
      >
        <div
          className={cn(
            "flex shrink-0 items-center justify-between gap-3",
            fillViewport ? "min-h-14 border-b border-border bg-surface/70 px-4 lg:px-6" : "mb-6",
          )}
        >
          <div>
            <h1
              className={cn(
                "font-semibold leading-tight tracking-[-0.03em]",
                fillViewport ? "text-lg" : "text-[26px] lg:text-[30px]",
              )}
            >
              {title}
            </h1>
            {description ? (
              <p className="mt-1 text-[13px] text-muted-foreground">{description}</p>
            ) : null}
          </div>
          <Button
            variant="outline"
            size="sm"
            className="hidden gap-2 rounded-[10px] px-3 lg:inline-flex"
            aria-label="Open workspace search"
            onClick={() => setCommandOpen(true)}
          >
            <Search size={14} /> Search
            <kbd className="ml-1 rounded border border-border px-1 font-mono text-[10px]">Ctrl / ⌘ K</kbd>
          </Button>
        </div>
        {fillViewport ? <div className="min-h-0 flex-1">{children}</div> : children}
      </main>

      <MobileTabBar
        items={[
          ...MOBILE_NAV.map((item) => ({
            href: `/workspaces/${current}/${item.href}`,
            label: item.label,
            icon: item.icon,
            active: isActive(`/workspaces/${current}/${item.href}`),
          })),
        ]}
        more={[
          ...MOBILE_MORE.map((item) => ({
            href: `/workspaces/${current}/${item.href}`,
            label: item.label,
            icon: item.icon,
            active: isActive(`/workspaces/${current}/${item.href}`),
          })),
          { href: "/dashboard", label: "Dashboard", icon: LayoutGrid },
        ]}
      />

      <CommandPalette
        workspaceId={current}
        open={commandOpen}
        onOpenChange={setCommandOpen}
      />
    </div>
  );
}
