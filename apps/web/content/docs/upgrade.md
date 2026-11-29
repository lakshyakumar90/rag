# Production Upgrade (v2) — Guide, Examples & Architecture

The `upgrade` release turns RAG Workspace from a basic document search chatbot into a complete, observable AI knowledge workspace. Whether you are a developer or a non-technical user, this guide explains **what each feature does, why it exists, and how it works with real examples**.

---

## Plain-English Guide & Examples

### 1. Projects, Working Context & Weekly Summary
Instead of mixing every document and chat together, **Projects** let you organize work into focused spaces (for example, a project named `Atlas` for your backend architecture).

Inside a project (`/workspaces/[id]/projects/[projectId]`):
- **Attached Documents**: Scope chat and workflows to only the PDFs, Markdown files, or imported URLs belonging to that project.
- **Approved Brief**: A short summary of the project's goal. Once approved, it is automatically included in the system prompt when chatting in that project.
- **Tasks (`open`, `in_progress`, `blocked`, `done`)**: Track what is finished, what is actively being worked on, and what is stuck.
- **Decisions, Constraints & Open Questions**: Record team agreements (e.g., *"Use Zustand for lightweight UI state"* or *"All background jobs must be idempotent"*). Approved items guide every answer in project chat.
- **Generate Weekly Update**: Automatically combines all 4 sources into a structured Markdown report (`Accomplishments`, `Approved Decisions`, `Scope Changes`, `Blockers`, `Next Steps`, and `Missing Information`).

**Example — Generating a Weekly Update for `Atlas`:**
1. Attach 4 documents (2 PDFs + 2 imported URL guides) to `Atlas`.
2. Add tasks: mark 2 as `done`, 1 as `blocked` (*"Migrate Socket.IO rooms to Redis adapter"*), and 1 as `in_progress`.
3. Approve 2 decisions/constraints and ask a few questions in `Atlas` chat (populating project memory).
4. Click **Generate Weekly Update** — the UI immediately renders the drafted Markdown report with every section filled in and an **Approve Artifact** button.

---

### 2. Cognitive Memory (Automatic + Selective)
**Memory** (`/workspaces/[id]/memory`) lets the workspace remember facts, preferences, and rules across conversations without you repeating yourself.

It has **3 tiers**:
- **Semantic Facts**: Durable facts about your team or stack (e.g., *"Our team uses BullMQ with Redis for background workers."*). If a new fact contradicts an older one (e.g., *"We switched from Redux to Zustand"*), the older memory is marked `superseded` automatically.
- **Episodic Summaries**: Short `Q: ... | A: ...` summaries captured automatically after substantive chat turns.
- **Procedural Rules**: Standing instructions (e.g., *"rule: Always include TypeScript examples"*).

**How embedding and retrieval work:**
- **No manual embedding needed**: Whenever a memory is saved (either automatically after chat or manually in the Memory page), the backend automatically generates its vector embedding.
- **Only relevant memories are loaded**: Chat **never** dumps all memories into every prompt. On each question, it filters to active, non-expired memories in your scope, includes up to **200 tokens** of procedural rules, and ranks semantic/episodic memories by:
  - `0.55 × vector similarity + 0.20 × confidence + 0.15 × importance + 0.10 × recency`
  - Only the **top 5** memories (within a **600-token** budget) are injected into an isolated `<memory>` block.

**Example:**
If you have 50 stored memories (some about HR policies, some about React state, some about BullMQ) and you ask *"How should we configure BullMQ retries?"*, only the BullMQ/Node.js memories are retrieved and injected—HR memories are ignored.

---

### 3. RAG Evaluation Studio (`/evals`)
**Evals** lets you test whether your RAG system actually retrieves the right documents and gives faithful answers—before or after you change models, chunking, or prompts.

- **Golden Dataset**: A named test suite (folder of questions), e.g. `"Architecture QA"`.
- **Eval Case**: One test question inside a dataset, with optional ground truth:
  - `Question`: e.g., *"When should we choose Redux Toolkit over Context API?"*
  - `Expected Answer` *(optional)*: A reference answer for comparison.
  - `Expected Documents / Chunks` *(optional, captured automatically when you click **`+ Eval`** on a chat message)*: Which documents should be retrieved.

**What happens when you click Run Eval:**
1. **Retrieval Metrics**:
   - **Recall@5**: Did the expected documents appear in the top 5 retrieved chunks?
   - **MRR & NDCG@5**: Were the right documents ranked near `#1`?
2. **Answer Quality Metrics**:
   - **Faithfulness**: Are every claim in the answer actually supported by the retrieved chunks (no hallucination)?
   - **Answer Relevancy**: Did the answer address the question asked?
   - **Citation Accuracy**: Do `[1]`, `[2]` citations match the retrieved sources?

**Example:**
Click **`+ Eval`** on a great (or bad) answer in Chat to promote it into `"Architecture QA"`, open `/evals`, select `"Architecture QA"` to inspect all questions inside it, and click **Run Eval**. You get a per-run trend chart, KPI cards, and a per-question Pass/Fail breakdown.

---

### 4. Grounded Chat, Confidence, Citations & Pinning
- **Split-Screen Citation Viewer**: Click any `[1]` or `[2]` pill under an answer to open the exact PDF page or highlighted Markdown excerpt side-by-side.
- **Confidence Badges (`High` / `Medium` / `Low`)**: Combines retrieval score, citation coverage, and faithfulness checks so you know at a glance how well-grounded an answer is.
- **Retrieval Inspector (`Inspect`)**: Shows the rewritten query, cache hit/miss, retrieval latency, and per-chunk dense/lexical/RRF/rerank scores.
- **Project Switching & Pinning**: Switching projects in Chat when a thread already has messages opens a confirmation dialog (**Continue in this chat** vs **Open in a new chat**). Important threads can be pinned to the top of the sidebar.
- **CLI & BYOK Providers**: Supports API keys (OpenAI, Anthropic, OpenAI-compatible), local Ollama, and local host CLIs (**OpenCode CLI**, **Codex CLI**, **Claude Code CLI**). Standalone questions skip unnecessary CLI query-rewrite/title subprocesses for fast responses.

---

### 5. Documents, URL Import & Storage Resilience
- Upload PDF, DOCX, TXT, Markdown, or Notion ZIP files, or import public **URLs** and **GitHub repositories**.
- Open any document inline in a new browser tab or download it directly. Uploaded files are stored in S3-compatible storage, mirrored to `data/storage`, and automatically reconstructed from indexed chunks if ephemeral dev storage is reset.

---

## Technical Architecture & Phases

### Phase 1: Retrieval Accuracy & Ingestion Isolation
- **Calibrated Cross-Encoder Reranking (`apps/api/services/retrieval.py`)**: Fuses top-20 dense + top-20 lexical candidates via RRF (`k=60`), optionally reranks via HuggingFace TEI (`BAAI/bge-reranker-v2-m3`, `RERANK_THRESHOLD=0.35`), and falls back to calibrated cosine + RRF gating (`RETRIEVAL_COSINE_THRESHOLD=0.25`, `RETRIEVAL_RRF_MIN_SCORE=0.012`).
- **Contextual Retrieval & Small-to-Big Chunking**: Hierarchical parent (~1,000 tokens) and child (~250 tokens) chunks with `context_header` prepended before embedding and FTS indexing.
- **Isolated OCR Queue & Multilingual FTS**: Dedicated `ingest-ocr` worker for scanned PDFs with vision-LLM fallback (`OCR_MIN_CONFIDENCE=65.0`), plus PostgreSQL `'simple'` FTS + `pg_trgm` GIN indexing.

### Phase 2: From-Scratch Eval Engine, Live Confidence & CI Gate
- Tables: `eval_datasets`, `eval_cases`, `eval_runs`, `eval_results`.
- REST API: `/api/v1/workspaces/{workspace_id}/evals/datasets`, `/cases`, `/runs`, `/runs/{run_id}` + async ARQ task `run_eval_suite`.
- Threshold-gated CLI (`evals/evaluate.py --fast --markdown --fail-under-recall 0.80 --fail-under-faithfulness 0.80 --fail-under-citation 0.80`).

### Phase 3: 4-Tier Cognitive Memory & Light GraphRAG
- `workspace_memories` table (`semantic`, `episodic`, `procedural`, `active`/`superseded` lineage) + `consolidate_turn_memory` worker.
- `entities` and `entity_edges` tables for permission-aware 1–2 hop recursive CTE GraphRAG merged into hybrid RRF fusion.

### Phase 4: Multi-Replica Scaling & Research Agent Workflows
- Redis Pub/Sub stream cancellation (`chat:cancel:<stream_id>`), RBAC-safe Redis query cache, `TRUSTED_PROXY_CIDRS`, email invitations, and 8-step Research Agent mode.

### Phase 5: Product-Grade UI Overhaul
- Split-screen citation viewer, live confidence badges, retrieval inspector drawer, Projects + Weekly Update workflow UI, full-width Usage & Analytics, Evals Studio with dataset case viewer, and Memory Manager.
