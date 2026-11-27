"""Controlled action execution, exact-payload approval, and scheduled updates."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.action import ActionRequest, ScheduledProjectUpdate
from models.membership import Membership
from models.project import ProjectTask
from services.exceptions import (
    InvalidStateTransitionError,
    ProjectAccessDeniedError,
    ProjectNotFoundError,
)
from services.projects import ProjectService
from services.workspaces import WorkspaceContext

ALLOWED_ACTIONS = {"create_project_ticket"}


def hash_payload(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ActionService:
    """Enforces allowlisted, exact-payload-approved, idempotent external actions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_draft(
        self,
        context: WorkspaceContext,
        *,
        action_type: str,
        payload: dict,
        idempotency_key: str,
        project_id: uuid.UUID | None = None,
        adapter: str = "internal_ticket",
    ) -> ActionRequest:
        if action_type not in ALLOWED_ACTIONS:
            raise InvalidStateTransitionError()
        if project_id is not None:
            await ProjectService(self._session).require_access(
                context, project_id, require_edit=True
            )
        existing = (
            await self._session.execute(
                select(ActionRequest).where(
                    ActionRequest.idempotency_key == idempotency_key
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        req = ActionRequest(
            id=uuid.uuid4(),
            workspace_id=context.workspace.id,
            project_id=project_id,
            actor_user_id=context.user.id,
            action_type=action_type,
            adapter=adapter,
            idempotency_key=idempotency_key,
            payload=payload,
            payload_hash=hash_payload(payload),
            payload_version=1,
            state="draft",
            irreversible=True,
        )
        self._session.add(req)
        await self._session.commit()
        await self._session.refresh(req)
        return req

    async def update_draft(
        self,
        context: WorkspaceContext,
        action_id: uuid.UUID,
        *,
        payload: dict,
    ) -> ActionRequest:
        req = await self._session.get(ActionRequest, action_id)
        if req is None or req.workspace_id != context.workspace.id:
            raise ProjectNotFoundError()
        if req.state in ("executing", "succeeded"):
            raise InvalidStateTransitionError()
        req.payload = payload
        req.payload_hash = hash_payload(payload)
        req.payload_version += 1
        # Any payload edit invalidates prior approval.
        req.state = "draft"
        req.approved_by = None
        req.approved_at = None
        req.approval_expires_at = None
        req.approved_payload_hash = None
        await self._session.commit()
        await self._session.refresh(req)
        return req

    async def submit_for_approval(
        self, context: WorkspaceContext, action_id: uuid.UUID
    ) -> ActionRequest:
        req = await self._session.get(ActionRequest, action_id)
        if req is None or req.workspace_id != context.workspace.id:
            raise ProjectNotFoundError()
        if req.state != "draft":
            raise InvalidStateTransitionError()
        req.state = "pending_approval"
        await self._session.commit()
        await self._session.refresh(req)
        return req

    async def approve(
        self,
        context: WorkspaceContext,
        action_id: uuid.UUID,
        *,
        expires_in_seconds: int = 3600,
    ) -> ActionRequest:
        req = await self._session.get(ActionRequest, action_id)
        if req is None or req.workspace_id != context.workspace.id:
            raise ProjectNotFoundError()
        if req.state not in ("draft", "pending_approval"):
            raise InvalidStateTransitionError()
        if req.project_id is not None:
            await ProjectService(self._session).require_access(
                context, req.project_id, require_edit=True
            )
        now = datetime.now(UTC)
        req.state = "pending_approval"
        req.approved_by = context.user.id
        req.approved_at = now
        req.approval_expires_at = now + timedelta(seconds=expires_in_seconds)
        req.approved_payload_hash = req.payload_hash
        await self._session.commit()
        await self._session.refresh(req)
        return req

    async def execute(
        self,
        context: WorkspaceContext,
        action_id: uuid.UUID,
        *,
        executor_fn=None,
        dry_run: bool = False,
        now: datetime | None = None,
    ) -> ActionRequest:
        req = await self._session.get(ActionRequest, action_id)
        if req is None or req.workspace_id != context.workspace.id:
            raise ProjectNotFoundError()
        if req.state == "succeeded":
            return req
        if req.state != "pending_approval" or req.approved_by is None:
            raise InvalidStateTransitionError()

        when = now or datetime.now(UTC)
        if req.approval_expires_at is None:
            raise InvalidStateTransitionError()
        exp = (
            req.approval_expires_at
            if req.approval_expires_at.tzinfo
            else req.approval_expires_at.replace(tzinfo=UTC)
        )
        if exp <= when:
            raise InvalidStateTransitionError()

        # Bind execution to exact approved payload hash.
        if req.approved_payload_hash != hash_payload(req.payload):
            raise InvalidStateTransitionError()

        # Re-check permissions immediately before execution.
        if req.project_id is not None:
            await ProjectService(self._session).require_access(
                context, req.project_id, require_edit=True
            )

        if dry_run:
            return req

        req.state = "executing"
        await self._session.commit()

        try:
            if executor_fn is not None:
                ext_id = await executor_fn(req)
                req.external_id = str(ext_id)
            elif req.action_type == "create_project_ticket" and req.project_id:
                task = ProjectTask(
                    id=uuid.uuid4(),
                    project_id=req.project_id,
                    workspace_id=req.workspace_id,
                    title=str(req.payload.get("title") or "Approved Ticket"),
                    description=req.payload.get("description"),
                    state="open",
                    origin="human",
                    approved_by=req.approved_by,
                    approved_at=req.approved_at,
                )
                self._session.add(task)
                await self._session.flush()
                req.external_id = str(task.id)
            req.state = "succeeded"
            req.last_error = None
        except TimeoutError as exc:
            # Uncertain external outcome: mark unknown and require status check.
            req.state = "unknown"
            req.last_error = f"Timeout: {exc}"[:400]
        except Exception as exc:
            req.state = "failed"
            req.last_error = f"{type(exc).__name__}: {exc}"[:400]

        await self._session.commit()
        await self._session.refresh(req)
        return req

    async def reconcile_uncertain(
        self,
        context: WorkspaceContext,
        action_id: uuid.UUID,
        *,
        check_fn,
    ) -> ActionRequest:
        """Resolve an ``unknown`` outcome by querying external provider status."""
        req = await self._session.get(ActionRequest, action_id)
        if req is None or req.workspace_id != context.workspace.id:
            raise ProjectNotFoundError()
        if req.state != "unknown":
            raise InvalidStateTransitionError()
        outcome, ext_id = await check_fn(req)
        if outcome == "succeeded":
            req.state = "succeeded"
            if ext_id is not None:
                req.external_id = str(ext_id)
            req.last_error = None
        elif outcome == "failed":
            req.state = "failed"
        await self._session.commit()
        await self._session.refresh(req)
        return req

    async def upsert_schedule(
        self,
        context: WorkspaceContext,
        project_id: uuid.UUID,
        *,
        enabled: bool,
        schedule_expr: str = "0 9 * * 1",
        timezone: str = "UTC",
        recipient_user_ids: list[uuid.UUID] | None = None,
    ) -> ScheduledProjectUpdate:
        await ProjectService(self._session).require_access(
            context, project_id, require_lead=True
        )
        recipients: list[str] = []
        for uid in recipient_user_ids or []:
            ws_mem = (
                await self._session.execute(
                    select(Membership.id).where(
                        Membership.workspace_id == context.workspace.id,
                        Membership.user_id == uid,
                    )
                )
            ).scalar_one_or_none()
            if ws_mem is None:
                raise ProjectAccessDeniedError()
            recipients.append(str(uid))

        sched = (
            await self._session.execute(
                select(ScheduledProjectUpdate).where(
                    ScheduledProjectUpdate.project_id == project_id
                )
            )
        ).scalar_one_or_none()
        if sched is None:
            sched = ScheduledProjectUpdate(
                id=uuid.uuid4(),
                workspace_id=context.workspace.id,
                project_id=project_id,
                created_by=context.user.id,
                enabled=enabled,
                schedule_expr=schedule_expr,
                timezone=timezone,
                recipient_user_ids=recipients,
            )
            self._session.add(sched)
        else:
            sched.enabled = enabled
            sched.schedule_expr = schedule_expr
            sched.timezone = timezone
            sched.recipient_user_ids = recipients
        await self._session.commit()
        await self._session.refresh(sched)
        return sched

    async def prepare_change_summary(
        self, project_id: uuid.UUID, *, summary_payload: dict
    ) -> dict | None:
        """Deduplicate opt-in scheduled change summary; never send if disabled."""
        sched = (
            await self._session.execute(
                select(ScheduledProjectUpdate).where(
                    ScheduledProjectUpdate.project_id == project_id
                )
            )
        ).scalar_one_or_none()
        if sched is None or not sched.enabled:
            return None
        digest = hash_payload(summary_payload)
        if sched.last_digest_hash == digest:
            return None
        sched.last_digest_hash = digest
        sched.last_run_at = datetime.now(UTC)
        await self._session.commit()
        return {
            "project_id": str(project_id),
            "timezone": sched.timezone,
            "recipient_user_ids": sched.recipient_user_ids,
            "digest": digest,
            "summary": summary_payload,
        }
