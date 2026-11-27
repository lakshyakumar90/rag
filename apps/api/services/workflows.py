"""Code-defined weekly-update workflow, durable checkpoints, and editable artifacts."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.document import Document, DocumentChunk
from models.project import ProjectDecision, ProjectTask
from models.workflow import (
    ProjectArtifact,
    ProjectArtifactVersion,
    WorkflowRun,
    WorkflowStep,
)
from services.exceptions import ProjectNotFoundError, VersionConflictError
from services.memory import MemoryService
from services.projects import ProjectService
from services.workspaces import WorkspaceContext


class WeeklyUpdateWorkflowService:
    """Executes the versioned ``weekly_update`` v1 workflow and manages artifacts."""

    TEMPLATE_KEY = "weekly_update"
    TEMPLATE_VERSION = "v1"

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def launch(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        idempotency_key: str,
        memory_enabled: bool = True,
        title: str | None = None,
    ) -> WorkflowRun:
        await ProjectService(self._session).require_access(
            context, project_id, require_edit=True
        )
        existing = (
            await self._session.execute(
                select(WorkflowRun).where(
                    WorkflowRun.idempotency_key == idempotency_key
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        run = WorkflowRun(
            id=uuid.uuid4(),
            workspace_id=context.workspace.id,
            project_id=project_id,
            actor_user_id=context.user.id,
            template_key=self.TEMPLATE_KEY,
            template_version=self.TEMPLATE_VERSION,
            idempotency_key=idempotency_key,
            status="pending",
            inputs={
                "memory_enabled": memory_enabled,
                "title": title or "Weekly Project Update",
            },
            checkpoint={"completed_steps": []},
        )
        self._session.add(run)
        await self._session.commit()
        await self._session.refresh(run)
        return run

    async def execute_run(
        self, context: WorkspaceContext, workflow_run_id: uuid.UUID
    ) -> tuple[WorkflowRun, ProjectArtifact]:
        run = await self._session.get(WorkflowRun, workflow_run_id)
        if run is None or run.workspace_id != context.workspace.id:
            raise ProjectNotFoundError()

        if run.status == "cancelled":
            raise RuntimeError("Workflow run was cancelled")

        proj_svc = ProjectService(self._session)
        await proj_svc.require_access(context, run.project_id, require_edit=True)

        run.status = "running"
        await self._session.flush()

        checkpoint = dict(run.checkpoint or {})
        completed = set(checkpoint.get("completed_steps") or [])

        # Step 1: gather_evidence
        if "gather_evidence" not in completed:
            doc_ids = await proj_svc.visible_project_document_ids(
                context, run.project_id
            )
            chunks: list[dict] = []
            if doc_ids:
                rows = (
                    await self._session.execute(
                        select(DocumentChunk, Document.filename)
                        .join(Document, Document.id == DocumentChunk.document_id)
                        .where(DocumentChunk.document_id.in_(doc_ids))
                        .limit(10)
                    )
                ).all()
                chunks = [
                    {
                        "chunk_id": str(c.id),
                        "document_id": str(c.document_id),
                        "filename": fname,
                        "page_number": c.page_number,
                        "excerpt": c.content[:200],
                    }
                    for c, fname in rows
                ]
            tasks = (
                await self._session.execute(
                    select(ProjectTask).where(
                        ProjectTask.project_id == run.project_id
                    )
                )
            ).scalars().all()
            gathered = {
                "evidence_count": len(chunks),
                "chunks": chunks,
                "done_tasks": [t.title for t in tasks if t.state == "done"],
                "blocked_tasks": [t.title for t in tasks if t.state == "blocked"],
                "open_tasks": [
                    t.title for t in tasks if t.state in ("open", "in_progress")
                ],
            }
            self._session.add(
                WorkflowStep(
                    id=uuid.uuid4(),
                    workflow_run_id=run.id,
                    step_key="gather_evidence",
                    status="succeeded",
                    evidence_refs=chunks,
                    output=gathered,
                )
            )
            checkpoint["gathered"] = gathered
            completed.add("gather_evidence")
            checkpoint["completed_steps"] = sorted(completed)
            run.checkpoint = checkpoint
            await self._session.commit()

        # Step 2: recall_decisions
        if "recall_decisions" not in completed:
            decisions = (
                await self._session.execute(
                    select(ProjectDecision).where(
                        ProjectDecision.project_id == run.project_id,
                        ProjectDecision.status == "approved",
                    )
                )
            ).scalars().all()
            mem_enabled = bool(run.inputs.get("memory_enabled", True))
            mems, rules = await MemoryService(self._session).retrieve_for_prompt(
                context.workspace.id,
                user_id=context.user.id,
                project_id=run.project_id,
                query_text="weekly update decisions blockers",
                memory_enabled=mem_enabled,
            )
            recalled = {
                "approved_decisions": [
                    f"{d.title}: {d.content}" for d in decisions
                ],
                "memory_refs": [str(m.id) for m in [*mems, *rules]],
                "memory_contents": [m.content for m in mems],
            }
            self._session.add(
                WorkflowStep(
                    id=uuid.uuid4(),
                    workflow_run_id=run.id,
                    step_key="recall_decisions",
                    status="succeeded",
                    memory_refs=recalled["memory_refs"],
                    output=recalled,
                )
            )
            checkpoint["recalled"] = recalled
            completed.add("recall_decisions")
            checkpoint["completed_steps"] = sorted(completed)
            run.checkpoint = checkpoint
            await self._session.commit()

        # Step 3: draft_update (idempotent: reuse existing artifact for this run)
        existing_art = (
            await self._session.execute(
                select(ProjectArtifact).where(
                    ProjectArtifact.workflow_run_id == run.id
                )
            )
        ).scalar_one_or_none()
        if existing_art is None:
            gathered = checkpoint.get("gathered", {})
            recalled = checkpoint.get("recalled", {})
            missing: list[str] = []
            if not gathered.get("done_tasks"):
                missing.append("No completed tasks recorded for accomplishments.")
            if not recalled.get("approved_decisions"):
                missing.append("No approved project decisions recorded.")
            if not gathered.get("chunks"):
                missing.append("No project evidence documents attached.")

            sections = {
                "accomplishments": gathered.get("done_tasks", []),
                "approved_decisions": recalled.get("approved_decisions", []),
                "scope_changes": recalled.get("memory_contents", []),
                "blockers": gathered.get("blocked_tasks", []),
                "next_steps": gathered.get("open_tasks", []),
                "missing_information": missing,
            }
            existing_art = ProjectArtifact(
                id=uuid.uuid4(),
                workspace_id=context.workspace.id,
                project_id=run.project_id,
                workflow_run_id=run.id,
                artifact_type=self.TEMPLATE_KEY,
                title=str(run.inputs.get("title") or "Weekly Project Update"),
                status="draft",
                current_version=1,
                created_by=context.user.id,
            )
            self._session.add(existing_art)
            await self._session.flush()
            self._session.add(
                ProjectArtifactVersion(
                    id=uuid.uuid4(),
                    artifact_id=existing_art.id,
                    version_number=1,
                    origin="machine_draft",
                    sections=sections,
                    citations=gathered.get("chunks", []),
                )
            )
            self._session.add(
                WorkflowStep(
                    id=uuid.uuid4(),
                    workflow_run_id=run.id,
                    step_key="draft_update",
                    status="succeeded",
                    evidence_refs=gathered.get("chunks", []),
                    memory_refs=recalled.get("memory_refs", []),
                    output={"artifact_id": str(existing_art.id)},
                )
            )
            completed.add("draft_update")
            checkpoint["completed_steps"] = sorted(completed)
            run.checkpoint = checkpoint

        run.status = "completed"
        await self._session.commit()
        await self._session.refresh(run)
        await self._session.refresh(existing_art)
        return run, existing_art

    async def edit_artifact(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        artifact_id: uuid.UUID,
        *,
        expected_version: int,
        sections: dict,
        feedback_accepted: bool | None = None,
        feedback_notes: str | None = None,
    ) -> tuple[ProjectArtifact, ProjectArtifactVersion]:
        await ProjectService(self._session).require_access(
            context, project_id, require_edit=True
        )
        art = await self._session.get(ProjectArtifact, artifact_id)
        if art is None or art.project_id != project_id:
            raise ProjectNotFoundError()
        if art.current_version != expected_version:
            raise VersionConflictError()

        latest = (
            await self._session.execute(
                select(ProjectArtifactVersion)
                .where(ProjectArtifactVersion.artifact_id == art.id)
                .order_by(ProjectArtifactVersion.version_number.desc())
                .limit(1)
            )
        ).scalar_one()
        next_ver = art.current_version + 1
        art.current_version = next_ver
        art.status = "draft"
        ver = ProjectArtifactVersion(
            id=uuid.uuid4(),
            artifact_id=art.id,
            version_number=next_ver,
            origin="human_edit",
            sections=sections,
            citations=latest.citations,
            edited_by=context.user.id,
            feedback_accepted=feedback_accepted,
            feedback_notes=feedback_notes,
        )
        self._session.add(ver)
        await self._session.commit()
        await self._session.refresh(art)
        await self._session.refresh(ver)
        return art, ver

    async def approve_artifact(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        artifact_id: uuid.UUID,
    ) -> ProjectArtifact:
        await ProjectService(self._session).require_access(
            context, project_id, require_edit=True
        )
        art = await self._session.get(ProjectArtifact, artifact_id)
        if art is None or art.project_id != project_id:
            raise ProjectNotFoundError()
        now = datetime.now(UTC)
        art.status = "approved"
        art.approved_by = context.user.id
        art.approved_at = now
        latest = (
            await self._session.execute(
                select(ProjectArtifactVersion)
                .where(
                    ProjectArtifactVersion.artifact_id == art.id,
                    ProjectArtifactVersion.version_number == art.current_version,
                )
            )
        ).scalar_one()
        latest.approved_by = context.user.id
        latest.approved_at = now
        latest.feedback_accepted = True

        # Approved artifacts may propose candidate memories (drafts never do).
        decisions = latest.sections.get("approved_decisions") or []
        if decisions:
            await MemoryService(self._session).create_memory(
                context.workspace.id,
                context.user.id,
                "episodic",
                f"Weekly update approved ({art.title}): " + "; ".join(decisions[:3]),
                scope="project",
                project_id=project_id,
                status="candidate",
                confidence_provenance="approved_artifact_proposal",
                source_key=f"artifact:{art.id}:v{art.current_version}",
            )
        await self._session.commit()
        await self._session.refresh(art)
        return art

    async def export_markdown(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        artifact_id: uuid.UUID,
    ) -> str:
        await ProjectService(self._session).require_access(context, project_id)
        art = await self._session.get(ProjectArtifact, artifact_id)
        if art is None or art.project_id != project_id:
            raise ProjectNotFoundError()
        ver = (
            await self._session.execute(
                select(ProjectArtifactVersion)
                .where(
                    ProjectArtifactVersion.artifact_id == art.id,
                    ProjectArtifactVersion.version_number == art.current_version,
                )
            )
        ).scalar_one()
        sec = ver.sections or {}
        lines = [f"# {art.title} (v{ver.version_number} · {art.status})", ""]
        for key, label in (
            ("accomplishments", "Accomplishments"),
            ("approved_decisions", "Approved Decisions"),
            ("scope_changes", "Scope Changes"),
            ("blockers", "Blockers"),
            ("next_steps", "Next Steps"),
            ("missing_information", "Missing Information"),
        ):
            items = sec.get(key) or []
            lines.append(f"## {label}")
            if items:
                lines.extend(f"- {item}" for item in items)
            else:
                lines.append("- None")
            lines.append("")
        return "\n".join(lines)
