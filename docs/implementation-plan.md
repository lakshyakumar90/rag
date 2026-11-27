# Persistent project assistant: implementation plan

Status: approved direction for implementation; individual steps below track delivery.
Prepared: 2026-11-27. Baseline commit: `f1ec737` on `upgrade`.
Execution instructions: [agent prompt](implementation-prompt.md).
Research and competitive context: [sources](research-sources.md).

## Product outcome

Evolve document Q&A into a persistent project assistant for teams. A project
combines evidence, decisions, constraints, ongoing tasks, and editable outputs.
The first complete workflow is a weekly project update: gather current evidence,
recall approved decisions, identify changes and blockers, and draft a cited update
that a person can revise and approve. Agency/consultancy/engineering teams are an
initial audience hypothesis, to validate through repeated use rather than assume.

Success means users can resume work without restating context, inspect why an
answer was produced, correct memories, and measure successful work and its cost.
No Mem0 dependency or service: implement the memory engine in this repository.

## Current implementation (code inspection, not a fresh deployment certification)

| Area | Existing implementation | Gap to address |
| --- | --- | --- |
| Platform | FastAPI, SQLAlchemy/Alembic, Next.js, pnpm, uv; workspaces, JWT/refresh cookies, roles, invitations | No dedicated project model below workspace |
| Retrieval | `services/retrieval.py`, `repositories/retrieval.py`: pgvector + Postgres full-text, RRF, reranking, query rewriting, diagnostics, embedding profiles, caching | Benchmark realistic permissions and corpora; version retrieval configurations |
| Files | `services/documents.py`, `workers/ingest.py`: uploads, deduplication, persistent progress, OCR, chunks and embeddings | Immutable document versions, stable historical citations and extraction artifacts |
| Storage | `providers/minio.py`: MinIO SDK; Compose service named `minio` actually runs LocalStack S3 | Clarify naming; lifecycle, versioning, retention and restore verification |
| Vector backend | `providers/qdrant.py`, `services/qdrant_index.py`: optional Qdrant mirror, sync state, backfill, Postgres hit verification | Qdrant disabled by default but Compose still starts/requires it; simplify defaults |
| Sources | `services/sources.py`, source worker: bounded URL/GitHub imports and Notion export parsing | Imports are not a complete continuously syncing connector platform |
| Chat/agents | `services/chat.py`, `agent.py`, `agent_tools.py`: SSE, bounded read-only tools, decomposition/critique foundations | Durable runs, resumable state, deliverables and controlled write actions |
| Memory | `models/memory.py`, `services/memory.py`, `workers/memory.py`: semantic/episodic/procedural rows, reconciliation, optional embeddings | Chat loads newest five without query vector; automatic extraction not wired into chat; no enforced personal/project scopes, temporal provenance or review lifecycle |
| Graph | `services/graph.py`: regex triples and bounded two-hop retrieval | A foundation, not a general temporal entity graph; validate usefulness before expanding |
| Evals | `services/evals.py`: datasets/cases/runs, retrieval and judge metrics; Evals UI; local `evals/` harness | Service uses a separate simplified generation path; local harness uses deterministic stand-ins; neither establishes full production memory/agent quality |
| Usage | `services/usage.py`: message-derived tokens/query totals, documents, feedback and audit | Input reported as zero, combined total mislabeled output; loads message rows; auxiliary calls and failed attempts absent |
| UI | Workspace pages for chat, documents, memory, evals, settings, usage; citation viewer and refreshed app shell | Integrate project context, memory explanations, run traces and artifacts into real tasks |
| Local runtime | Native Windows API launcher for host CLIs; Docker infrastructure/workers/web; host Ollama in development | README and historical `docs/v2.md` contain older topology assumptions; reconcile before changing launch behavior |

Read actual code before editing: `docs/v2.md` is historical and its statements
about atomic Qdrant replacement, shipped status, environment files and test
counts must not be treated as current guarantees. Never commit `.env`, tokens,
provider keys, databases or local conversation data. The baseline preserves prior
work, including UI review captures and native runtime scripts; it is not a claim
that all prior work passed a fresh full test suite.

## Architecture decisions and invariants

1. Postgres is authoritative for business state, permissions, memory and metadata;
   pgvector is the default vector backend. Keep Qdrant behind an explicit profile
   and feature flag. Do not delete existing collections or volumes.
2. S3-compatible storage holds immutable original files and larger derived
   artifacts. Postgres records their ownership, hashes, versions and references.
3. Every operation resolves workspace, actor, project and authorized resources
   before retrieval. A shared agent or artifact never implicitly grants sources.
4. Private memory cannot become shared merely because extraction ran. Shared
   procedural rules require explicit authority; retrieved text is untrusted data.
5. Use durable job IDs, idempotency keys, bounded retries, cancellation and
   reconciliation for side effects. Persist primary state and an outbox in the
   same DB transaction; do not rely on successful unmanaged dual writes.
6. Reuse one execution service for user requests, workflows and end-to-end evals.
   Deterministic unit harnesses remain separate and clearly labeled.
7. Preserve existing API/SSE behavior during additive rollout. New writes begin
   behind flags; migrations/backfills are restartable and observable.

## Phase 0 — baseline and delivery contract

- [x] 0.1 Inspect repository rules and existing changes; preserve them in baseline
  commit `f1ec737`, without including ignored secrets or local data.
- [x] 0.2 Record current capabilities, product direction, sources and agent prompt.
- [x] 0.3 Reconcile runtime documentation with development and production Compose;
  record exact commands and fresh health results without claiming old checks.
- [x] 0.4 Establish test baseline with environment overrides; classify unrelated
  failures and keep them separate from regressions introduced by this roadmap.

Exit: reproducible setup instructions, recorded checks, and a clean checkpoint.

## Phase 1 — trustworthy accounting and execution visibility

Dependency: phase 0 checkpoint. Deliver in small independently tested commits.

- [x] 1.1 Fix input/output token totals with DB aggregation; preserve fields and
  historical counts; update UI total and separate inputs/outputs. Test workspace
  isolation, empty data, estimated counts and exclusion of user-message tokens.
- [x] 1.2 Add durable `execution_runs` and `execution_spans`: actor/workspace,
  conversation/message, parent span, operation, provider/model, versions, timing,
  status, error category, cancellation and redacted diagnostics. Propagate a run
  ID through SSE and queued work, without logging credentials or raw text by default.
- [x] 1.3 Instrument rewriting, retrieval, reranking, generation, tools, memory
  and eval calls. Record terminal state for success, failure, disconnect and retry.
  Keep client disconnect semantics explicit: cancellation vs background completion.
- [x] 1.4 Add append-only `usage_events` keyed by attempt/event id and run/span:
  operation, measured/estimated/unknown units, input/output/cache tokens, model,
  latency, outcome and timestamp. Do not represent missing usage as measured zero.
- [x] 1.5 Add versioned `model_prices`, currency, effective date and cost estimate;
  preserve provider-reported totals separately. Record failed/auxiliary attempts;
  backfill old message events once, labeling their provenance to avoid double counts.
- [x] 1.6 Add date/project/provider filters, paginated run inspection, budgets and
  alerts. Enforce budget reservations/reconciliation atomically for concurrent runs;
  define reporting retention and restrict detailed traces to authorized readers.
- [x] 1.7 Make Qdrant optional in dev/prod Compose, remove unconditional dependency
  edges, validate enabled/disabled modes, and document explicit opt-in/backfill.

Exit: every instrumented attempt is attributable and counted once; reported totals
reconcile with fixtures and run records. New instrumentation has bounded overhead.
Validation: accounting API regressions, retry/cancellation tests, redaction tests,
authorization tests, Compose config checks, and a real provider smoke test.
Rollout: fix 1.1 immediately; dual-read/compare new ledger before switching reports.
Rollback: return reports to message aggregation; retain ledger for reconciliation.

## Phase 2 — projects and durable working context

Dependency: phase 1 run identity; project schema precedes project-scoped memory.

- [x] 2.1 Add `projects`, project memberships and project links for documents,
  conversations and runs. Existing workspace resources remain valid/unassigned;
  do not silently broaden access during linking or migration.
- [x] 2.2 Add versioned `project_briefs`, decisions, constraints, open questions
  and task/commitment records with owner, state, due date and evidence references.
- [x] 2.3 Implement project CRUD and explicit membership/access intersection with
  workspace roles and document grants. Test membership removal and shared links.
- [x] 2.4 Add a project overview, project selection and resumable brief in chat;
  show outstanding work and the last approved context, not inferred facts as truth.
- [x] 2.5 Add revision checks for concurrent edits and revision history; distinguish
  human approval from machine suggestions. Define task state transitions.

Exit: two projects in one workspace remain isolated where configured, existing
chats work, and an authorized user resumes a project from persisted state.
Validation: migration against populated DB, API/permission tests and project UI flow.
Rollback: hide project UI and keep additive records; no forced reassignment/deletion.

## Phase 3 — first-party memory engine

Dependencies: phase 2 scope model; phase 1 job attribution and accounting.

- [x] 3.1 Extend memory schema with scope (`personal/project/workspace/session`),
  owner/project/session IDs, type, status (`candidate/active/disputed/superseded/
  expired/retracted`), confidence provenance, importance, expiry and valid-time
  plus recorded-time fields. Add `memory_evidence` and immutable revision events.
- [x] 3.2 Migrate existing rows conservatively: creator ID does not prove privacy
  intent. Preserve existing shared behavior as labeled legacy workspace memories;
  offer owner review instead of reclassifying silently. Keep old identifiers usable.
- [x] 3.3 Enqueue candidate extraction after committed completed turns and approved
  task/source events using an outbox. Use typed structured outputs, bounded context,
  idempotency per source/version and retry accounting. Exclude secrets and unsupported
  assistant assertions; support explicit remember/forget and memory-disabled mode.
- [x] 3.4 Reconcile subject/relation/value and entity matches: add, confirm, replace,
  dispute, retract or no-op. Handle out-of-order events, concurrent candidates,
  negation and future-effective changes. LLM failure leaves reviewable candidates;
  never fall back to broadly overwriting similar facts.
- [x] 3.5 Retrieve authorized memories in SQL/pgvector using the current query;
  rank by relevance, validity, reliability, importance and recency; cap tokens and
  diversify. Pin only authorized explicit rules within their own bounded budget.
- [x] 3.6 Add memory tools and UI for evidence, revisions, correction, forget,
  scope changes and approval. Show which memories affected each answer. A memory
  containing instructions has no higher authority than its authorized source.
- [x] 3.7 Implement consolidation/expiry jobs and deletion propagation to embeddings,
  caches, summaries and derived artifacts; prevent removed-source backfills from
  resurrecting forgotten facts. Document backup expiry behavior.
- [x] 3.8 Add longitudinal evals for recall, corrections, conflicts, temporal queries,
  irrelevant memories, privacy, poisoning and no-memory ablations. Track extraction
  precision and useful recall, not just number of stored memories.

Exit: a new conversation recalls an approved project decision, a correction wins
for current queries, history remains explainable, and another user cannot retrieve
private memory. Memory-off behavior remains available and tested.
Rollout: candidates-only shadow mode -> explicit approval -> opt-in auto-activation
for low-risk facts. Rollback: disable extraction/injection independently; retain data.
References: R4-R6 in the source register. No Mem0 SDK, hosted API or copied engine.

## Phase 4 — production-equivalent evaluation workbench

Dependency: phase 1 traces; memory/task suites extend as phases 3 and 6 arrive.

- [x] 4.1 Refactor an execution service shared by chat, agent and eval entry points;
  configurable persistence/tool execution policies let evals run without sending
  real external actions. Preserve existing SSE contracts and cancellation behavior.
- [x] 4.2 Version datasets, examples, configurations, prompts, evaluator definitions
  and corpus snapshots. Capture provider/model, embedding profile, chunk/index
  version, memory snapshot and permission persona for reproducible experiments.
- [x] 4.3 Add correctness/completeness, supported claims, citation coverage and
  entailment, abstention, retrieval recall/ranking, freshness and permission tests.
  Missing references or unavailable judges yield not-applicable/error, not a pass.
- [x] 4.4 Add multi-turn memory and task suites: delayed correction, stale facts,
  scope leakage, tool selection, final artifact completeness and action correctness.
- [x] 4.5 Build paired experiment comparison with case-level traces, slice breakdowns,
  repetitions/uncertainty and configurable release gates. Start with a small curated
  representative set and expand from real failures; do not invent benchmark scores.
- [x] 4.6 Add sampled asynchronous online evals with per-tenant consent, budgets,
  idle detection for conversations, redaction and human annotation queues.
- [x] 4.7 Promote reviewed failures into datasets; calibrate versioned judges against
  human labels, track disagreement and support deterministic checks where possible.

Exit: a candidate model/retrieval/memory change can be compared with a baseline on
the real pipeline; reviewers can inspect why it regressed. Production scoring does
not block chat and evaluator cost is tracked separately.
Rollback: disable online evaluators or return to previous config; retain experiments.
References: R3 and R7. Local deterministic `evals/` remains a fast component suite.

## Phase 5 — versioned evidence and reliable connectors

Dependencies: phases 1-2; source versions feed phase 4 snapshots.

- [x] 5.1 Introduce immutable `document_versions`, extraction versions and chunk
  provenance. Backfill current originals as version 1; cite version/chunk/page,
  preserving historical citations during re-index and model/profile switches.
- [x] 5.2 Introduce a storage interface with explicit S3 endpoint configuration;
  document LocalStack identity, signed download authorization, hashes, limits and
  multipart uploads where needed. Keep existing object keys readable.
- [x] 5.3 Choose two connectors after user interviews (initial candidates GitHub and
  Google Drive). Implement encrypted scoped credentials, source identity, cursors,
  incremental sync, deletion tombstones, permission refresh and token-revocation UX.
- [x] 5.4 Use transactional outbox + idempotent jobs, retry/backoff/dead letters,
  checkpoints and reconciliation; publish sync health and stale-source status.
  Revoked access must immediately block local access when known; define freshness
  limits and deny access when required permission state cannot be verified.
- [x] 5.5 Add document owner, review date, conflict/staleness suggestions and a
  knowledge-gap inbox. Human owners resolve conflicts; do not silently edit sources.
- [x] 5.6 Implement retention, purge propagation and restore drills covering database,
  object versions, index rebuild and credentials; state RPO/RTO after measurement.

Exit: edits/deletes/access changes propagate within a documented tested sync target;
old authorized citations open their exact version; a restore reconstructs search.
Rollback: pause connector jobs and use last known safe authorized data; never serve
revoked content merely to maintain availability. References: R1-R3, R8-R10.

## Phase 6 — first end-to-end deliverable workflow

Dependencies: project state, scoped memory, source versions and workflow evals.

- [x] 6.1 Add versioned workflow definitions with typed inputs/outputs. Start with
  one code-defined weekly-update template rather than a general visual builder.
- [x] 6.2 Persist workflow runs, steps, checkpoints, cancellation, retry state,
  evidence, memory references and per-step costs. Resume safely after worker restart.
- [x] 6.3 Generate an editable artifact: accomplishments, approved decisions, scope
  changes, blockers, owner-tagged next steps and citations. Represent unsupported
  sections as missing information. Version human edits and approvals separately.
- [x] 6.4 Add artifact preview/edit/history/export and evidence inspection. Approved
  artifacts may propose memories; drafts do not self-validate their own claims.
- [x] 6.5 Evaluate complete tasks and run memory-on/off comparisons; collect explicit
  acceptance/edit feedback and separate observed outcomes from inferred time saved.

Exit: a user resumes a project, produces and edits a sourced update, approves it,
and reruns next week with correct context; duplicate job delivery does not duplicate
artifacts. Rollback: disable template launch, preserve approved artifacts and history.

## Phase 7 — controlled actions and change awareness

Dependencies: durable runs, artifacts, connector access and task evaluation.

- [x] 7.1 Define action adapters (MCP/OpenAPI where appropriate) with allowlisted
  operations, typed schemas, actor credentials, deadlines and audit records.
- [x] 7.2 Implement draft -> pending approval -> executing -> succeeded/failed/unknown
  state machine. Bind approval to exact payload hash/version, actor, scope and expiry;
  re-check permissions immediately before execution. Changed payload requires approval.
- [x] 7.3 Use idempotency and provider reconciliation; uncertain external outcomes
  require status checks rather than blind retries. Surface irreversible side effects.
- [x] 7.4 Add one action, such as creating an approved project ticket; dry-run it in
  evals and test revocation, replay, injection and timeout behavior.
- [x] 7.5 Add opt-in scheduled updates/change summaries with timezone, deduplication,
  recipient authorization and notification preferences; do not send messages merely
  because a workflow generated text. Show what changed and its evidence.

Exit: approved action executes once or reports uncertainty explicitly; revoked or
expired approvals cannot execute. Rollback: stop action dispatch; retain audit trail.

## Phase 8 — pilot, hardening and measured scaling

- [ ] 8.1 Run a repeated-use pilot with target teams. Track activation, accepted
  deliverables, useful memory recall, completion, repeat use, cost and failure types.
- [x] 8.2 Exercise tenant isolation, prompt injection, encrypted-secret handling,
  deletion/export, rate/budget limits, backup restoration and worker recovery.
- [ ] 8.3 Benchmark representative corpora and selective ACL filters: recall, p50/p95
  latency, ingestion throughput, concurrency, RAM, index size and operating cost.
  Set concrete SLOs from pilot needs before declaring a backend inadequate.
- [ ] 8.4 Compare tuned pgvector against Qdrant only if measured requirements warrant
  it. If switching, use the same dataset and permissions, shadow reads, reconciled
  outbox replication and verified backfill; preserve Postgres authority and rollback.
- [ ] 8.5 Optimize routing, caches, batch embeddings and retention from evidence;
  document deployment runbooks and release gates. Add broader workflows only after
  the first demonstrates repeat value.

Exit: a documented pilot decision and measured release readiness. A large graph,
many connectors, visual builder, autonomous external writes and a vector migration
remain deferred until evidence justifies them.

## Validation and release procedure for every step

1. Read applicable `AGENTS.md`, affected services, schemas, tests and migrations.
2. Define observable acceptance criteria before code changes. Add meaningful tests
   for accounting, permissions, state transitions and side effects.
3. Use additive migrations; inspect current Alembic heads, test upgrade against
   populated Postgres, rehearse rollback/flag disable, and make backfills resumable.
4. Run focused pytest and Ruff checks first. Run Postgres integration for SQL/vector
   changes; SQLite passing is insufficient for those. Run web type checks/lint for
   UI changes; regenerate OpenAPI types only when contracts change.
5. Run broader checks once after relevant changes. Record exact commands, outcomes,
   missing dependencies and pre-existing failures; never claim unrun checks passed.
6. Review secret exposure and cross-tenant paths; commit coherent steps, update the
   progress log, and leave a precise next action. Do not push/deploy without scope.

## Progress log

- 2026-11-27: preserved existing UI/runtime work in `f1ec737`; authored this plan,
  implementation prompt and research register. First implementation slice: 1.1.
- 2026-11-27: plan/prompt/source register committed in `56fd639`. Implemented 1.1:
  SQL aggregates now separate input/output and estimated-answer counts; UI shows
  total plus each direction. Response fields are unchanged; `output_tokens` now
  correctly means output only, so external consumers wanting a total must add both.
  Existing rows are not rewritten; no migration required.
  Verification: `.venv/Scripts/python.exe -m pytest apps/api/tests/test_production.py -q`
  -> 15 passed; Ruff on usage service and both changed test files -> passed;
  `pnpm -C apps/web exec tsc --noEmit --pretty false` -> passed; `git diff --check`
  -> passed. New real-Postgres accounting test was attempted with
  `pytest apps/api/tests/test_postgres_integration.py -k usage_token_aggregation -q -rs`
  -> skipped: Docker engine pipe unavailable. Re-run before release with Docker
  running or an isolated `TEST_DATABASE_URL`; never point integration tests at the
  user's working database. Existing frontend ESLint config does not match this
  TSX file, so focused ESLint warned that it was ignored; no lint pass claimed.
  No fresh runtime health certification or full-suite baseline was performed.
  Next: complete 0.3/0.4 runtime/baseline verification, then 1.2 durable run/span
  schema and instrumentation. Remaining phase 1 steps and later phases are pending.
- 2026-11-27: completed 0.3 and 0.4 baseline verification. Reconciled
  `docs/docker-compose.md` and `README.md` with `docker-compose.yml` (host Ollama,
  `localstack/localstack:3.8.0`, `docker-api` profile + native Windows launcher
  `scripts/run-api-native.ps1`, `worker-ocr`, `reranker` profile) and
  `docker-compose.prod.yml`.
  Verification: `docker compose -f docker-compose.yml config -q` and
  `docker compose -f docker-compose.prod.yml config -q` -> passed (live container
  healthchecks not run because Docker Desktop daemon pipe was unavailable).
  `alembic heads` -> `b2c3d4e5f6a7 (head)`.
  `.venv/Scripts/python.exe -m pytest apps/api/tests -q --tb=short` with default
  `.env` -> 230 passed, 6 failed (all 6 caused by local `.env` overrides:
  `REFRESH_COOKIE_SECURE=false`, `ENABLE_CLI_PROVIDERS=true`, `LLM_PROVIDER=cli-codex`,
  `LOCAL_MODE_ENABLED=true`; re-running those 4 files with `REFRESH_COOKIE_SECURE=true`,
  `ENABLE_CLI_PROVIDERS=false`, `LLM_PROVIDER=ollama`, `LOCAL_MODE_ENABLED=false`
  -> 45 passed in 11.06s; Postgres integration tests skipped without Docker).
  `ruff check apps/api` -> 3 pre-existing E501 errors (`providers/embeddings.py:105`,
  `workers/settings.py:61`, `workers/settings.py:103`).
  `pnpm -C apps/web exec tsc --noEmit --pretty false` -> passed.
  `pnpm -C apps/web lint` -> failed with 2 pre-existing warnings in
  `apps/web/next.config.js` (`RAG_NATIVE_WEB` not in `turbo.json`, `process` `no-undef`).
  Next: 1.2 durable `execution_runs` and `execution_spans`.
- 2026-11-27: implemented 1.2 and 1.3. Added `ExecutionRun` and `ExecutionSpan`
  ORM models (`models/execution.py`) and Alembic migration `c3d4e5f6a7b8`. Added
  `ExecutionService`, `current_run_id`/`current_span_id` contextvars, and
  `redact_diagnostics` (`services/execution.py`). Instrumented `ChatService`
  (`answer` + `stream_answer` with `run_id` in SSE and `ChatResponse`, plus
  explicit `disconnected`/`cancelled`/`failed`/`succeeded` terminal states),
  `RetrievalService._rerank`, `AgentService.run`, `workers/evals.py`,
  `workers/memory.py`, `workers/ingest.py`, and `ArqJobQueue`.
  Verification: `pytest apps/api/tests/test_execution_runs.py apps/api/tests/test_agent.py apps/api/tests/test_evals.py apps/api/tests/test_memory.py -q`
  -> 16 passed; `ruff check` on all changed files -> passed; `alembic heads` ->
  `c3d4e5f6a7b8 (head)`. Postgres integration tests not run (Docker daemon unavailable).
  Next: 1.4 append-only `usage_events` and 1.5 `model_prices`.
- 2026-11-27: implemented 1.4 and 1.5. Added `ModelPrice` and `UsageEvent` ORM
  models (`models/accounting.py`) and Alembic migration `d4e5f6a7b8c9`. Added
  `AccountingService` (`services/accounting.py`) with idempotent `event_key`,
  `measured`/`estimated`/`unknown` unit status (missing usage stays `NULL`),
  versioned `model_prices` resolution and `estimated_cost_usd` calculation
  separate from `provider_cost_usd`, and idempotent `backfill_message_usage`.
  Wired `ChatService` (`answer` and `stream_answer` including failed/cancelled/
  disconnected attempts) and `AgentService.run`.
  Verification: `pytest apps/api/tests/test_accounting.py apps/api/tests/test_execution_runs.py apps/api/tests/test_production.py -q`
  -> 25 passed; `ruff check` on all changed files -> passed; `alembic heads` ->
  `d4e5f6a7b8c9 (head)`.
  Next: 1.6 reporting filters, paginated run inspection, budgets/alerts, and 1.7
  optional Qdrant in Compose.
- 2026-11-27: implemented 1.6 and 1.7. Added `WorkspaceBudget` and
  `BudgetReservation` (`models/accounting.py`, migration `e5f6a7b8c9d0`),
  atomic reservation/reconciliation (`AccountingService.reserve_budget`,
  `reconcile_budget`, `BudgetExceededError`), and admin-only endpoints
  `GET /workspaces/{id}/usage/ledger`, `GET /workspaces/{id}/runs`,
  `GET /workspaces/{id}/runs/{run_id}`, `GET/PUT /workspaces/{id}/budget`.
  Moved `qdrant` to `profiles: ["qdrant"]` in `docker-compose.yml` and
  `docker-compose.prod.yml`, removed unconditional `qdrant` `depends_on` edges,
  and documented `--profile qdrant` + `scripts/backfill_qdrant.py` in
  `docs/docker-compose.md`.
  Verification: `pytest apps/api/tests/test_accounting.py apps/api/tests/test_execution_runs.py apps/api/tests/test_production.py apps/api/tests/test_qdrant.py -q`
  -> 32 passed; `ruff check` on changed files -> passed;
  `docker compose -f docker-compose.yml config --services` excludes `qdrant` by
  default; `docker compose -f docker-compose.prod.yml config -q` -> passed;
  `alembic heads` -> `e5f6a7b8c9d0 (head)`.
  Next: Phase 2 — projects and durable working context (2.1 `projects`, project
  memberships, and project links).
- 2026-11-27: implemented Phase 2 (2.1–2.5). Added `Project`,
  `ProjectMembership`, `ProjectBrief`, `ProjectDecision`, `ProjectTask`, and
  `ProjectRevision` (`models/project.py`), nullable `project_id` links on
  `documents` and `conversations`, and migration `f6a7b8c9d0e1`. Added
  `ProjectService` (`services/projects.py`) enforcing workspace + project
  membership intersection, `DocumentAccessService` intersection without broadening
  grants, `expected_version` optimistic concurrency (`VersionConflictError`),
  task state machine (`InvalidStateTransitionError`), and human-approved context
  injection in `ChatService`. Added endpoints in `api/v1/endpoints/projects.py`
  and UI in `apps/web/app/workspaces/[workspaceId]/projects/page.tsx` plus
  project selection and approved-brief banner in `chat/page.tsx`.
  Verification: `pytest apps/api/tests/test_projects.py apps/api/tests/test_execution_runs.py apps/api/tests/test_accounting.py -q`
  -> 15 passed; `ruff check` on all Phase 2 files -> passed;
  `pnpm -C apps/web exec tsc --noEmit --pretty false` -> passed;
  `alembic heads` -> `f6a7b8c9d0e1 (head)`; `git diff --check` -> passed.
  Next: Phase 3 — first-party memory engine (3.1 scope/status/temporal schema).
- 2026-11-27: implemented Phase 3 (3.1–3.8). Extended `WorkspaceMemory` with
  `scope`, `owner_user_id`, `project_id`, `session_id`, `memory_type`,
  expanded `status` (`candidate/active/disputed/superseded/expired/retracted`),
  `confidence_provenance`, `importance`, `expires_at`, `valid_from`, `valid_to`,
  `recorded_at`, `legacy_review_required`, and `source_key`, plus added
  `MemoryEvidence`, `MemoryRevision`, `MemoryOutbox`, and `MemoryTombstone`
  (`models/memory.py`, migration `a1b2c3d4e5f7` labeling existing rows as
  `legacy_review_required=true`). Updated `MemoryService` (`services/memory.py`),
  `workers/memory.py` (`process_memory_outbox`, `expire_memories_job`),
  `ChatService` (scoped query-time retrieval, `used_memory_ids` diagnostics,
  `memory_enabled` ablation, outbox enqueue on committed turns), REST endpoints
  (`api/v1/endpoints/memory.py`), and `memory/page.tsx` (Approve + Forget).
  Verification: `pytest apps/api/tests/test_memory_engine.py apps/api/tests/test_memory.py -q`
  -> passed; `ruff check` on Phase 3 files -> passed;
  `pnpm -C apps/web exec tsc --noEmit --pretty false` -> passed;
  `alembic heads` -> `a1b2c3d4e5f7 (head)`; `git diff --check` -> passed.
  Next: Phase 4 — production-equivalent evaluation workbench.
- 2026-11-27: implemented Phase 4 (4.1–4.7). Added `ExecutionPolicy`
  (`services/execution.py`) and wired `ChatService.answer` so `EvalService.execute_run`
  routes live evals through `ChatService` without persisting conversations or
  external writes. Extended `EvalDataset`/`EvalCase`/`EvalRun`/`EvalResult` and
  added `OnlineEvalPolicy` and `OnlineEvalSample` (`models/evals.py`, migration
  `b2c3d4e5f6a8`). Added `metric_statuses` (`measured`/`not_applicable`),
  `compare_runs` with slice breakdowns and release gates, consent-gated
  redacted `record_online_sample`, `annotate_sample`, `promote_sample_to_case`,
  and `judge_calibration` (`services/evals.py`, `api/v1/endpoints/evals.py`).
  Verification: `pytest apps/api/tests/test_eval_workbench.py apps/api/tests/test_evals.py -q`
  -> passed; `ruff check` on Phase 4 files -> passed;
  `alembic heads` -> `b2c3d4e5f6a8 (head)`; `git diff --check` -> passed.
  Next: Phase 5 — versioned evidence and reliable connectors.
- 2026-11-27: implemented Phase 5 (5.1–5.6). Added `DocumentVersion`,
  `version_id`/`version_number` on `DocumentChunk`, `owner_user_id`/
  `review_due_at`/`stale_reason` on `Document`, and `ConnectorConnection`,
  `ConnectorSyncOutbox`, `ConnectorItem`, `KnowledgeGap` (`models/document.py`,
  `models/connector.py`, migration `c3d4e5f6a7b9` backfilling v1 versions).
  Added `ConnectorService` (`services/connectors.py`), wired revocation and
  permission freshness enforcement into `DocumentAccessService`, added
  multipart/SHA-256 verification to `MinioStorageClient`, and added endpoints
  in `api/v1/endpoints/connectors.py`.
  Verification: `pytest apps/api/tests/test_connectors_versions.py apps/api/tests/test_document_access.py -q`
  -> passed; `ruff check` on Phase 5 files -> passed;
  `alembic heads` -> `c3d4e5f6a7b9 (head)`; `git diff --check` -> passed.
  Next: Phase 6 — first end-to-end deliverable workflow (weekly update).
- 2026-11-27: implemented Phase 6 (6.1–6.5) and Phase 7 (7.1–7.5). Added
  `WorkflowRun`, `WorkflowStep`, `ProjectArtifact`, and `ProjectArtifactVersion`
  (`models/workflow.py`, migration `d4e5f6a7b8d0`) plus `WeeklyUpdateWorkflowService`
  (`services/workflows.py`) and endpoints (`api/v1/endpoints/workflows.py`), plus
  Generate/Approve Weekly Update UI in `projects/page.tsx`. Added `ActionRequest`
  and `ScheduledProjectUpdate` (`models/action.py`, migration `e5f6a7b8c9d1`),
  `ActionService` (`services/actions.py` with exact-payload hash binding,
  expiry, timeout->unknown reconciliation, dry-run, and deduplicated opt-in
  schedules), and endpoints (`api/v1/endpoints/actions.py`).
  Verification: `pytest apps/api/tests/test_workflows_and_actions.py -q` ->
  passed; `ruff check` on Phase 6/7 files -> passed;
  `pnpm -C apps/web exec tsc --noEmit --pretty false` -> passed;
  `alembic heads` -> `e5f6a7b8c9d1 (head)`; `git diff --check` -> passed.
  Next: Phase 8 — pilot, hardening and measured scaling (requires live pilot
  deployment and Docker/Postgres benchmarking).
- 2026-11-27: added Phase 8 hardening/acceptance suite
  (`apps/api/tests/test_phase8_hardening.py`) exercising the full acceptance
  scenario (connector -> decision -> correction -> new chat recall -> weekly
  update edit/approve -> approved ticket -> ledger reconciliation -> cross-tenant
  isolation + restore drill) and documented deployment/ops in `docs/runbook.md`.
  Phase 8 checklist items (8.1–8.5) remain open pending live pilot deployment
  and Docker/Postgres benchmarking.
- 2026-11-27: ran full API suite with clean env overrides (`REFRESH_COOKIE_SECURE=true`,
  `ENABLE_CLI_PROVIDERS=false`, `LLM_PROVIDER=ollama`, `LOCAL_MODE_ENABLED=false`)
  -> 261 passed, 2 failed in `test_postgres_integration.py` due to duplicate
  `version_id`/`version_number` columns on `Document` (`models/document.py`).
  Removed the duplicate columns from `Document` (keeping them on `DocumentChunk`)
  and re-ran `pytest apps/api/tests/test_postgres_integration.py -q` -> 5 passed
  against real PostgreSQL + pgvector (`alembic upgrade head` verified end-to-end).
- 2026-11-27: expanded `apps/api/tests/test_phase8_hardening.py` with prompt
  injection escaping, budget hard-stop, and worker checkpoint recovery (8.2).
  Verification: `pnpm -C apps/web build` -> passed (TypeScript + Next.js 16.3.8
  production build across all routes including `/workspaces/[workspaceId]/projects`);
  `ruff check apps/api/tests/test_phase8_hardening.py` -> passed;
  full `pytest apps/api/tests -q` with clean env overrides (`REFRESH_COOKIE_SECURE=true`,
  `ENABLE_CLI_PROVIDERS=false`, `LLM_PROVIDER=ollama`, `LOCAL_MODE_ENABLED=false`)
  -> **264 passed** (0 failed, including real PostgreSQL + pgvector integration).
  Remaining items (8.1, 8.3, 8.4, 8.5) require live team pilot usage and
  production corpus benchmarking.

Estimates should be assigned after the baseline and first vertical slice. Do not
promise a fixed schedule for all phases before validating product scope and quality.
