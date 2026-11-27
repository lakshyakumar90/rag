---
version: 1
slug: "apps-web-app-page-tsx"
primary_target: "apps/web/app/page.tsx"
related_targets: ["apps/web/app/dashboard/page.tsx", "apps/web/app/workspaces/[workspaceId]/chat/page.tsx", "apps/web/app/workspaces/[workspaceId]/documents/page.tsx", "apps/web/components/app-shell.tsx"]
---

Scope: Operate — the authenticated RAG workspace (dashboard, documents, chat, members, settings, auth).

Audience: developers and small teams doing long, repeatable document-review sessions at a desk, sometimes on a phone. Job: get a grounded answer and verify its source. Proof: real uploaded documents, real streamed tokens, real citation chips. Constraints: responsive to 320px, real data only, no invented metrics.

## Direction contract

THESIS: A calm, card-led workspace where each document's progress is legible at a glance. It refuses the previous monochrome console's bare lists and instead uses color as a small, functional vocabulary for state and category.

OWN-WORLD: Warm off-white canvas (#f6f7f9), white panels with 16px radii and soft offset shadows, ink #15171c, indigo accent #4f46e5, and six muted icon-tile tints (blue, violet, amber, green, rose, slate). Geist Sans throughout; mono only for identifiers and counts.

STORY: The visitor lands on a dashboard with real workspace counts, opens a workspace, uploads a document, and watches a step timeline move from reading through chunking to searchable.

FIRST VIEWPORT: A sticky brand header, a greeting panel, three summary tiles with colored icon badges, then workspace cards beside a "Get started" checklist. On mobile: a top bar plus a five-slot bottom tab bar with a More menu.

FORM: Studio product dashboard, user-pinned from the supplied reference screenshot; seed user-pinned.

SIGNATURE INTERACTION: The ingestion pipeline timeline — connected check/active/pending nodes with factual sub-lines under the active chunking step.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
