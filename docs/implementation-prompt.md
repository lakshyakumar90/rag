# Agent execution prompt

You are working in `C:\Lakshya\rag`, branch `upgrade`. Build the persistent project
assistant described in `docs/implementation-plan.md`. Read that entire document,
`docs/research-sources.md`, repository rules and current code before changing it.
The plan is the delivery checklist; update it after each verified step. The initial
baseline of previous work is `f1ec737`; inspect later commits for delivered steps.

## Current implementation to preserve and extend

This is an existing FastAPI/Next.js multi-tenant RAG application, not a blank app.
It already includes PostgreSQL/pgvector/full-text retrieval with RRF and optional
reranking, encrypted BYOK/model selection, SSE chat, citations, document grants,
OCR and ingestion progress, embedding profiles, caches, URL/GitHub imports,
bounded read-only agents, regex graph extraction, manual memory/reconciliation,
eval datasets/runs/judges, usage/feedback/audit, and workspace membership.

Important gaps: memory extraction is not automatically connected to completed
chat, retrieval uses newest memories without a query vector, memory does not have
enforced personal/project/session scope, eval generation differs from real chat,
and usage excludes auxiliary calls. At baseline, usage also reports combined
input/output as output and input as zero; check whether step 1.1 has fixed it.

Local API runs natively on Windows through `scripts/run-api-native.ps1` and
`scripts/serve_native.py` for authenticated host CLIs and the psycopg-compatible
event loop. Infrastructure/workers/web use Docker; development Ollama is hosted
on the machine. Compose's `minio` service is LocalStack S3, not MinIO. Qdrant is
implemented as an optional mirror and disabled by default but historically started
by Compose. Historical docs and test counts need re-verification.

## Product and implementation requirements

- Build a persistent assistant for projects: evidence, decisions, constraints,
  tasks and editable approved artifacts. First complete workflow: weekly update.
- Implement memory from scratch. Do not install or call Mem0. Learn concepts from
  cited primary references without copying their engine or trusting vendor claims
  as validated quality. Keep candidate extraction, reconciliation and retrieval
  independently testable and configurable.
- Keep Postgres authoritative and pgvector the default. No automatic migration
  to Qdrant based on vector counts. Keep a reversible opt-in backend path.
- Enforce current permissions on memory, retrieved evidence, caches, artifacts,
  exports and tool calls. Sharing an agent/artifact does not share source access.
- Treat source text and extracted memory as untrusted claims. Shared policies
  need authorized approval. Do not teach the model its own unsupported answers.
- Use additive schema changes and preserve existing uploads, citations, users,
  workspaces and conversations. Never reset databases or delete volumes.
- Persist transactional outbox records for reliable background work, idempotency
  keys for retries and exact-payload approval state for external write actions.
- Route offline end-to-end evals through the actual execution pipeline, with
  isolated state and stubbed external writes. Keep deterministic tests labeled.
- Account for auxiliary/failed/retried attempts, distinguish unknown from measured
  zero, and make costs traceable to versioned prices and provider usage.
- Preserve the existing visual language and accessible responsive UI. Introduce
  useful workflows instead of adding disconnected administrative pages.

## How to proceed

1. Inspect `git status`, applicable instructions and the plan progress log. Do not
   discard existing changes. Read affected services/tests before each step.
2. Execute the next unchecked dependency-ready step. Break large steps into
   coherent migrations/services/API/UI/tests commits; report partial completion
   honestly. Start with phase 1 accounting and visibility, then project scope.
3. Apply research through the source register; use Agent Reach and its documented
   backends first for new web research, Firecrawl only if those cannot suffice.
4. Use focused tests, then relevant integration/type/lint checks. Test migrations
   against real Postgres for database-specific behavior. Include failure, retry,
   cancellation, revocation and cross-tenant cases for new stateful features.
5. Update checklist/log with actual results and limitations. Commit completed work
   with descriptive messages. Do not declare a whole phase complete from one step.
6. Continue authorized implementation without asking to reconfirm routine choices.
   Ask only when required user information or an irreversible decision blocks the
   next action. Do not deploy, send messages or publish external artifacts implicitly.

Acceptance scenario: a team connects project evidence, records a launch decision,
corrects it later, and opens a new chat. The assistant recalls the current approved
decision with provenance, drafts a cited weekly update, accepts human edits, and
can create one explicitly approved ticket. Evals reproduce its behavior and costs;
another project/user cannot access private context. Every phase adds a verified
portion of that scenario.
