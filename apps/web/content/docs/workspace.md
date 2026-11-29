## Add and index a source

1. Sign in, open a workspace and go to **Documents**.
2. Upload a file or import a URL or public GitHub repository. Upload the ZIP file for a supported Notion export.
3. Follow the row status. Upload progress covers browser transfer. After upload, the indexing display follows the API's current phase and reports pages and chunks as they become known.
4. Once the source is ready, ask a question that should be answered by it. A failed row can be inspected and retried using reindex.

PDFs can retain page references. Markdown and DOCX can retain heading paths. Unpaginated content may have no page number.

## Ask and verify

In **Chat**, choose a provider and model in the composer. Send a question or a follow-up. Use the source chips under the answer to inspect the returned snippets. The answer action row contains feedback and regeneration controls where applicable. Stop is available while a stream is active. A connection test belongs under **Settings**, where it can use the configured provider and model.

Enable agent mode when you want available tools to help answer a question. The agent can search documents, calculate values, summarize an accessible document, or use configured web search. Regular chat follows the retrieval-and-answer pipeline.

## Share or restrict access

Invite teammates from **Members**. Workspace roles govern administrative capabilities. A document can be workspace-visible or restricted with explicit grants. After changing a grant, check the result using the account whose access changed.


## v2 Workspace UI Surfaces

- **Documents Open, Download & Source Import**: Open any indexed document inline in a new browser tab or download it directly (`GET /api/v1/workspaces/{id}/documents/{doc_id}/file`). Uploads mirror to local disk (`data/storage`) and fall back to chunk reconstruction if object storage is reset.
- **Projects, Working Context & Weekly Updates**: Create projects in **Projects**, attach documents, approve a project brief, track tasks (`open`, `in_progress`, `blocked`, `done`) and decisions/constraints, and run **Generate Weekly Update** to produce and preview a Markdown status report.
- **Chat Scoping & Conversation Pinning**: Switch project scope from the Chat header (choosing whether to continue in the current thread or start a new chat when messages already exist) and pin/unpin important conversations in the sidebar.
- **Split-Screen Citation Viewer & Confidence Badges**: Click any `[n]` citation pill in chat to inspect the PDF page or highlighted Markdown/code passage, and view `High / Medium / Low` confidence badges with score breakdowns.
- **Retrieval Inspector Drawer**: Click `Inspect` on an assistant message to view rewritten queries, cache hit/miss, latency, and per-chunk dense/lexical/RRF/rerank scores.
- **Evals & Cognitive Memory**: Create datasets, inspect all eval cases/questions, and run evaluations in `/workspaces/[id]/evals`; manage semantic, episodic, and procedural memories in `/workspaces/[id]/memory`.
