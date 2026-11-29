## Add and index a source

1. Sign in, open a workspace and go to **Documents**.
2. Upload a file (PDF, DOCX, TXT, Markdown, or Notion ZIP) or import a public **URL** or **GitHub repository**.
3. Follow the row status. Upload progress covers browser transfer; after upload, the indexing display follows the API's current phase (`queued`, `extracting`, `chunking`, `embedding`, `ready`).
4. Click a document row's open icon to preview it in a new tab, or download it directly.

**Example:** Import `https://react.dev/learn/managing-state` as a URL source, wait for its status to reach `ready`, and immediately ask questions about React state in Chat.

PDFs retain page references; Markdown and DOCX retain heading paths.

---

## Organize work with Projects & Weekly Updates

1. Go to **Projects** and click **Create Project** (for example, `Atlas`).
2. Open the project to attach documents, write and approve a **Project Brief**, add **Tasks** (`open`, `in_progress`, `blocked`, `done`), and record **Decisions, Constraints & Open Questions**.
3. Click **Generate Weekly Update** to compile completed tasks, approved decisions, project memories, blockers, next steps, and any missing information into a Markdown report.

**Example:** Record a constraint *"All background jobs must be idempotent"*, mark two tasks `done`, and click **Generate Weekly Update** to preview and approve the draft report.

---

## Ask and verify in Chat

In **Chat**, choose a **Project** scope at the top (or keep `All workspace documents`) and select your provider/model in the composer.

- **Project switching**: If your current thread already has messages, switching projects opens a dialog letting you **Continue in this chat** or **Open in a new chat**.
- **Pinning**: Hover over any conversation in the sidebar and click the pin icon to keep important threads at the top.
- **Citations & Confidence**: Click `[1]`, `[2]` source pills to open the split-screen citation viewer, check the `High / Medium / Low` confidence badge, or click **Inspect** to view retrieval scores and latency.
- **Agent mode**: Enable **Agent** when you want multi-step tool use (document search, calculator, document summarization, or configured web search).

---

## Memory, Evals, and Usage

- **Memory (`/memory`)**: View or add **Semantic Facts**, **Episodic Summaries**, and **Procedural Rules**. New memories are embedded automatically, and only the top relevant memories are injected into Chat.
- **Evals (`/evals`)**: Create a **Golden Dataset**, add **Eval Cases** (or promote any chat answer with **`+ Eval`**), inspect all questions inside the selected dataset, and run evaluations to measure Recall@5, Faithfulness, Answer Relevancy, and Citation Accuracy.
- **Usage (`/usage`)**: Track token usage and requests across BYOK API providers and local CLI providers, inspect most-asked/low-confidence queries in Analytics, and review the workspace Audit Log.
- **Members (`/members`)**: Invite teammates and manage workspace roles or per-document access grants.

See [Production Upgrade (v2)](/docs/upgrade) for a full walkthrough with examples.
