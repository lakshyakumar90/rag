"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useTheme } from "next-themes";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Brain,
  Check,
  CheckCircle2,
  ChevronRight,
  Database,
  FileSearch,
  FileText,
  FlaskConical,
  GitBranch,
  Globe2,
  Layers3,
  MessageSquareText,
  Moon,
  Quote,
  Scissors,
  Search,
  ShieldCheck,
  Sparkles,
  Sun,
  UploadCloud,
  Users,
} from "lucide-react";
import { BrandMark, BrandName } from "../brand";
import { IconTile, type TileTone } from "../ui/icon-tile";
import { useAuth } from "../../lib/auth/auth-provider";

const NAV_LINKS = [
  { href: "#pipeline", label: "How it works" },
  { href: "#capabilities", label: "Capabilities" },
  { href: "/docs", label: "Docs" },
  { href: "/floorplan", label: "Architecture" },
];

const CAPABILITIES = [
  {
    icon: Scissors,
    tone: "blue" as TileTone,
    title: "Small-to-Big chunking",
    body: "Sections are indexed with their surrounding context so a hit keeps the meaning of the original page.",
  },
  {
    icon: Search,
    tone: "violet" as TileTone,
    title: "Cross-encoder reranking",
    body: "A second pass orders candidates by relevance before anything reaches the model.",
  },
  {
    icon: Brain,
    tone: "green" as TileTone,
    title: "Four-tier memory",
    body: "Working, episodic, semantic and procedural memory keep long research sessions coherent.",
  },
  {
    icon: FlaskConical,
    tone: "amber" as TileTone,
    title: "Eval studio",
    body: "Run a suite against your own corpus and inspect every score, answer and retrieved source.",
  },
  {
    icon: ShieldCheck,
    tone: "rose" as TileTone,
    title: "Workspace permissions",
    body: "Every document is scoped to its workspace, with server-enforced roles and per-document grants.",
  },
  {
    icon: Database,
    tone: "slate" as TileTone,
    title: "Your storage, your keys",
    body: "Postgres, Qdrant and S3-compatible object storage run in your own environment.",
  },
];

const SOURCES = [
  { icon: FileText, tone: "rose" as TileTone, name: "Product handbook.pdf", meta: "PDF · 42 pages" },
  { icon: Globe2, tone: "blue" as TileTone, name: "docs.example.com/guide", meta: "Web page · 3 sections" },
  { icon: GitBranch, tone: "slate" as TileTone, name: "lakshya/rag", meta: "GitHub · main" },
];

function AreaChart() {
  const line =
    "M0 118 C24 112 34 88 58 92 C82 96 92 72 118 78 C144 84 154 58 180 64 C204 70 218 46 244 54 C270 62 282 38 308 44 C334 50 348 30 374 36 C400 42 414 24 440 30 C466 36 480 20 506 26 C534 32 556 18 600 14";
  return (
    <svg viewBox="0 0 600 140" className="h-36 w-full" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 40 H600 M0 80 H600 M0 120 H600" stroke="var(--border)" strokeWidth="1" />
      <path d={`${line} L600 140 L0 140 Z`} fill="var(--accent)" fillOpacity="0.1" />
      <path d={line} fill="none" stroke="var(--accent)" strokeWidth="2.5" strokeLinecap="round" />
      <circle cx="600" cy="14" r="4" fill="var(--accent)" />
    </svg>
  );
}

function ProductPreview() {
  return (
    <div className="panel overflow-hidden shadow-panel">
      <div className="flex h-11 items-center gap-2 border-b border-border bg-muted/50 px-4">
        <span className="size-2.5 rounded-full bg-tile-rose/70" />
        <span className="size-2.5 rounded-full bg-tile-amber/70" />
        <span className="size-2.5 rounded-full bg-tile-green/70" />
        <span className="mx-auto rounded-md bg-surface px-3 py-1 font-mono text-[10px] text-muted-foreground">
          app.rag.workspace / overview
        </span>
      </div>

      <div className="grid lg:grid-cols-[11rem_minmax(0,1fr)_15rem]">
        <div className="hidden border-r border-border bg-muted/25 p-3 lg:block">
          <div className="flex items-center gap-2 px-2 py-2">
            <BrandMark className="size-7 rounded-lg" />
            <span className="text-[11px] font-semibold">RAG</span>
          </div>
          <div className="mt-3 space-y-1">
            {[
              { icon: Layers3, label: "Overview", active: true },
              { icon: FileText, label: "Documents" },
              { icon: MessageSquareText, label: "Chat" },
              { icon: FlaskConical, label: "Evals" },
              { icon: Users, label: "Members" },
            ].map((item) => (
              <div
                key={item.label}
                className={`flex items-center gap-2 rounded-lg px-2 py-2 text-[11px] ${
                  item.active ? "bg-accent/10 font-medium text-accent" : "text-muted-foreground"
                }`}
              >
                <item.icon size={14} /> {item.label}
              </div>
            ))}
          </div>
        </div>

        <div className="min-w-0 p-4 sm:p-5">
          <p className="text-[12px] text-muted-foreground">Research workspace</p>
          <h3 className="mt-0.5 text-[17px] font-semibold tracking-[-0.03em]">Good morning, Ada</h3>
          <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[
              { icon: FileText, tone: "blue" as TileTone, value: "128", label: "Documents" },
              { icon: Layers3, tone: "violet" as TileTone, value: "3,412", label: "Chunks" },
              { icon: Quote, tone: "green" as TileTone, value: "96%", label: "Cited answers" },
              { icon: CheckCircle2, tone: "amber" as TileTone, value: "24", label: "Evals passed" },
            ].map((tile) => (
              <div key={tile.label} className="rounded-xl border border-border bg-surface p-3">
                <IconTile icon={tile.icon} tone={tile.tone} size="sm" />
                <p className="tabular mt-3 text-[17px] font-semibold leading-none">{tile.value}</p>
                <p className="mt-1 text-[10px] text-muted-foreground">{tile.label}</p>
              </div>
            ))}
          </div>
          <div className="mt-4 rounded-xl border border-border bg-surface p-4">
            <div className="flex items-center justify-between">
              <p className="text-[12px] font-medium">Queries this week</p>
              <span className="tabular text-[10px] text-muted-foreground">illustrative data</span>
            </div>
            <AreaChart />
          </div>
          <div className="mt-3 rounded-xl border border-border bg-surface p-4">
            <p className="text-[12px] font-medium">Recent activity</p>
            <div className="mt-3 space-y-2.5">
              {[
                { icon: UploadCloud, tone: "blue" as TileTone, text: "Indexed product-handbook.pdf", meta: "42 pages · 186 chunks" },
                { icon: MessageSquareText, tone: "violet" as TileTone, text: "Answered “What is our refund window?”", meta: "3 citations opened" },
              ].map((row) => (
                <div key={row.text} className="flex items-center gap-2.5">
                  <IconTile icon={row.icon} tone={row.tone} size="sm" />
                  <div className="min-w-0">
                    <p className="truncate text-[11px] font-medium">{row.text}</p>
                    <p className="truncate text-[10px] text-muted-foreground">{row.meta}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="border-t border-border p-4 lg:border-l lg:border-t-0">
          <p className="text-[12px] font-semibold">Sources</p>
          <div className="mt-3 space-y-2">
            {SOURCES.map((source) => (
              <div key={source.name} className="flex items-center gap-2.5 rounded-xl border border-border p-2.5">
                <IconTile icon={source.icon} tone={source.tone} size="sm" />
                <div className="min-w-0">
                  <p className="truncate text-[11px] font-medium">{source.name}</p>
                  <p className="truncate text-[10px] text-muted-foreground">{source.meta}</p>
                </div>
              </div>
            ))}
          </div>
          <p className="mt-5 text-[12px] font-semibold">Connectors</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {["Ollama", "OpenAI", "Anthropic", "Qdrant"].map((name) => (
              <span key={name} className="rounded-full border border-border bg-muted/50 px-2.5 py-1 text-[10px] text-muted-foreground">
                {name}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function RagLanding() {
  const { resolvedTheme, setTheme } = useTheme();
  const { user } = useAuth();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const signedIn = Boolean(user);

  return (
    <div className="min-h-dvh overflow-x-clip bg-background text-foreground">
      <header className="sticky top-0 z-40 border-b border-border bg-surface/90 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <Link href="/" className="flex items-center gap-2.5">
            <BrandMark className="size-8 rounded-[10px]" />
            <BrandName />
          </Link>
          <nav aria-label="Primary" className="hidden items-center gap-6 text-[12px] font-medium text-muted-foreground md:flex">
            {NAV_LINKS.map((link) => (
              <Link key={link.href} href={link.href} className="transition-colors hover:text-foreground">
                {link.label}
              </Link>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            <button
              type="button"
              aria-label="Toggle theme"
              onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
              className="grid size-9 place-items-center rounded-[10px] border border-border text-muted-foreground transition-colors hover:text-foreground"
            >
              {mounted && resolvedTheme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            {signedIn ? (
              <Link href="/dashboard" className="hidden h-9 items-center gap-1.5 rounded-[10px] border border-border px-3.5 text-[12px] font-medium sm:inline-flex">
                Dashboard <ArrowUpRight size={14} />
              </Link>
            ) : (
              <Link href="/login" className="hidden h-9 items-center rounded-[10px] border border-border px-3.5 text-[12px] font-medium sm:inline-flex">
                Sign in
              </Link>
            )}
            <Link
              href={signedIn ? "/dashboard" : "/register"}
              className="inline-flex h-9 items-center gap-1.5 rounded-[10px] bg-accent px-3.5 text-[12px] font-medium text-accent-foreground transition-transform hover:-translate-y-0.5"
            >
              {signedIn ? "Open workspace" : "Get started"} <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </header>

      <main>
        <section className="mx-auto max-w-7xl px-4 pb-14 pt-12 sm:px-6 sm:pt-16 lg:px-8 lg:pt-20">
          <div className="grid items-center gap-12 lg:grid-cols-[minmax(0,1.02fr)_minmax(0,0.98fr)]">
            <div className="result-in">
              <h1 className="text-balance text-[40px] font-semibold leading-[1.06] tracking-[-0.04em] sm:text-[56px] lg:text-[64px]">
                Build, share, optimize &amp; trust every answer.
              </h1>
              <p className="mt-6 max-w-xl text-pretty text-[15px] leading-7 text-muted-foreground sm:text-[16px]">
                A private workspace for your documents. Upload a file, ask a
                question, and follow every claim back to the exact chunk it came from.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Link
                  href={signedIn ? "/dashboard" : "/register"}
                  className="inline-flex h-11 items-center gap-2 rounded-[11px] bg-foreground px-5 text-[13px] font-medium text-background transition-transform hover:-translate-y-0.5"
                >
                  {signedIn ? "Open dashboard" : "Get started free"} <ArrowRight size={15} />
                </Link>
                <Link
                  href="/docs"
                  className="inline-flex h-11 items-center gap-2 rounded-[11px] border border-border bg-surface px-5 text-[13px] font-medium transition-colors hover:bg-muted"
                >
                  <BookOpen size={15} /> Read the docs
                </Link>
              </div>
              <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-[12px] text-muted-foreground">
                <span className="inline-flex items-center gap-1.5"><Check size={14} className="text-accent" /> Source-cited answers</span>
                <span className="inline-flex items-center gap-1.5"><Check size={14} className="text-accent" /> Workspace-scoped access</span>
                <span className="inline-flex items-center gap-1.5"><Check size={14} className="text-accent" /> Runs on your own stack</span>
              </div>
            </div>

            <div className="result-in rounded-2xl border border-border bg-surface p-4 shadow-panel">
              <div className="flex items-center gap-2 border-b border-border pb-3">
                <IconTile icon={MessageSquareText} tone="blue" size="sm" />
                <span className="text-[12px] font-medium">Ask a question</span>
                <span className="ml-auto rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">
                  Illustrative answer
                </span>
              </div>
              <p className="mt-4 text-[12px] text-muted-foreground">Question</p>
              <p className="mt-1 text-[14px] font-medium">What is our refund window?</p>
              <div className="mt-4 rounded-xl border border-border bg-background p-4">
                <p className="text-[12px] leading-6 text-muted-foreground">
                  Refunds are available within <span className="font-medium text-foreground">30 days</span> of
                  purchase, provided the item is unused and in its original packaging.
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {[1, 2, 3].map((n) => (
                    <span key={n} className="inline-flex items-center gap-1 rounded-full bg-accent/10 px-2.5 py-1 text-[10px] font-medium text-accent">
                      <Quote size={10} /> [{n}] product-handbook.pdf
                    </span>
                  ))}
                </div>
              </div>
              <div className="mt-3 flex items-center gap-2 text-[11px] text-muted-foreground">
                <FileSearch size={14} className="text-accent" />
                Open a citation to read the exact chunk and page.
              </div>
            </div>
          </div>
        </section>

        <section className="border-y border-border bg-[#eef0f4] py-14 dark:bg-[#0c0c0c] sm:py-18">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="text-[24px] font-semibold tracking-[-0.035em] sm:text-[30px]">
                  One workspace, every source in reach.
                </h2>
                <p className="mt-2 text-[13px] text-muted-foreground">
                  Documents, answers and evidence in the same place.
                </p>
              </div>
              <span className="rounded-full border border-border bg-surface px-3 py-1 text-[10px] text-muted-foreground">
                Illustrative workspace preview
              </span>
            </div>
            <ProductPreview />
          </div>
        </section>

        <section id="pipeline" className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <h2 className="max-w-2xl text-balance text-[28px] font-semibold tracking-[-0.035em] sm:text-[36px]">
            From file to citation in one clear pipeline.
          </h2>
          <p className="mt-3 max-w-2xl text-[14px] leading-7 text-muted-foreground">
            Watch every document move through reading, chunking, embedding and
            indexing — with honest progress at each step.
          </p>
          <ol className="mt-10 grid gap-4 md:grid-cols-3">
            {[
              { icon: UploadCloud, tone: "blue" as TileTone, title: "Bring your sources", body: "PDF, DOCX, TXT, Markdown, Notion ZIP, web pages or a GitHub repository." },
              { icon: Scissors, tone: "violet" as TileTone, title: "Chunk and embed", body: "Text is split with context preserved, embedded, then confirmed in the search index." },
              { icon: Quote, tone: "green" as TileTone, title: "Ask and verify", body: "Answers stream with citations that open the exact chunk, document and page." },
            ].map((step, index) => (
              <li key={step.title} className="panel p-5">
                <div className="flex items-center justify-between">
                  <IconTile icon={step.icon} tone={step.tone} size="lg" />
                  <span className="tabular text-[12px] text-muted-foreground">0{index + 1}</span>
                </div>
                <h3 className="mt-5 text-[15px] font-semibold">{step.title}</h3>
                <p className="mt-2 text-[12px] leading-6 text-muted-foreground">{step.body}</p>
                {index < 2 ? <ChevronRight size={16} className="mt-4 hidden text-accent md:block" /> : null}
              </li>
            ))}
          </ol>
        </section>

        <section id="capabilities" className="border-y border-border bg-surface py-16 lg:py-24">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <h2 className="text-[28px] font-semibold tracking-[-0.035em] sm:text-[36px]">
              Built for answers you can check.
            </h2>
            <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {CAPABILITIES.map((item) => (
                <article key={item.title} className="soft-panel p-5">
                  <IconTile icon={item.icon} tone={item.tone} size="md" />
                  <h3 className="mt-4 text-[14px] font-semibold">{item.title}</h3>
                  <p className="mt-2 text-[12px] leading-6 text-muted-foreground">{item.body}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <div className="panel flex flex-col items-start gap-6 p-7 sm:p-10 lg:flex-row lg:items-center lg:justify-between">
            <div className="max-w-xl">
              <IconTile icon={Sparkles} tone="accent" size="lg" />
              <h2 className="mt-5 text-[26px] font-semibold tracking-[-0.035em] sm:text-[32px]">
                Put your documents to work.
              </h2>
              <p className="mt-2 text-[13px] leading-6 text-muted-foreground">
                Create a workspace, upload your first file, and ask a question you
                can actually verify.
              </p>
            </div>
            <Link
              href={signedIn ? "/dashboard" : "/register"}
              className="inline-flex h-11 items-center gap-2 rounded-[11px] bg-accent px-6 text-[13px] font-medium text-accent-foreground transition-transform hover:-translate-y-0.5"
            >
              {signedIn ? "Open dashboard" : "Create your workspace"} <ArrowRight size={15} />
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-border bg-surface py-8">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <Link href="/" className="flex items-center gap-2">
            <BrandMark className="size-7 rounded-lg" />
            <BrandName className="text-[13px]" />
          </Link>
          <nav className="flex flex-wrap gap-x-5 gap-y-2 text-[12px] text-muted-foreground">
            <Link href="/docs" className="hover:text-foreground">Docs</Link>
            <Link href="/floorplan" className="hover:text-foreground">Architecture</Link>
            <Link href="/login" className="hover:text-foreground">Sign in</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
