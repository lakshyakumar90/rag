"""Feedback, usage, analytics and audit endpoints."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from api.v1.dependencies import (
    AdminContext,
    MemberContext,
    get_feedback_service,
    get_usage_service,
)
from schemas import (
    AnalyticsResponse,
    AuditEntryResponse,
    FeedbackRequest,
    FeedbackResponse,
    UsageResponse,
)
from schemas.production import (
    ExecutionRunDetailResponse,
    ExecutionRunListResponse,
    ExecutionRunSummary,
    ExecutionSpanResponse,
    UsageLedgerResponse,
    WorkspaceBudgetRequest,
    WorkspaceBudgetResponse,
)
from services import FeedbackService, UsageService
from services.accounting import AccountingService

router = APIRouter(prefix="/workspaces", tags=["production"])


@router.post(
    "/{workspace_id}/messages/{message_id}/feedback",
    response_model=FeedbackResponse,
    summary="Rate an assistant answer (thumbs up/down with optional comment)",
)
async def set_feedback(
    message_id: uuid.UUID,
    payload: FeedbackRequest,
    context: MemberContext,
    service: Annotated[FeedbackService, Depends(get_feedback_service)],
) -> FeedbackResponse:
    return await service.set(context, message_id, payload)


@router.get(
    "/{workspace_id}/usage",
    response_model=UsageResponse,
    summary="Query/token/storage totals for the workspace",
)
async def usage(
    context: MemberContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
) -> UsageResponse:
    return await service.usage(context.workspace.id)


@router.get(
    "/{workspace_id}/usage/analytics",
    response_model=AnalyticsResponse,
    summary="Most asked questions, low-confidence answers and top cited documents",
)
async def analytics(
    context: AdminContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
) -> AnalyticsResponse:
    return await service.analytics(context.workspace.id)


@router.get(
    "/{workspace_id}/audit-log",
    response_model=list[AuditEntryResponse],
    summary="Recent sensitive actions in the workspace",
)
async def audit_log(
    context: AdminContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
) -> list[AuditEntryResponse]:
    return await service.audit(context.workspace.id)


@router.get(
    "/{workspace_id}/usage/ledger",
    response_model=UsageLedgerResponse,
    summary="Filtered usage ledger totals and budget alert status",
)
async def usage_ledger(
    context: AdminContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    provider: Annotated[str | None, Query()] = None,
) -> UsageLedgerResponse:
    acct = AccountingService(service._session)
    summary = await acct.ledger_summary(
        context.workspace.id,
        start_at=start_at,
        end_at=end_at,
        project_id=project_id,
        provider=provider,
    )
    budget = await acct.get_budget(context.workspace.id)
    limit_val = (
        float(budget.monthly_limit_usd)
        if budget and budget.monthly_limit_usd is not None
        else None
    )
    alert_triggered = False
    if budget and limit_val and limit_val > 0:
        spent, reserved = await acct.current_month_spend_and_reserved(
            context.workspace.id
        )
        pct = (float(spent + reserved) / limit_val) * 100.0
        alert_triggered = pct >= budget.alert_threshold_pct
    return UsageLedgerResponse(
        workspace_id=context.workspace.id,
        **summary,
        monthly_limit_usd=limit_val,
        alert_threshold_pct=budget.alert_threshold_pct if budget else None,
        alert_triggered=alert_triggered,
    )


@router.get(
    "/{workspace_id}/runs",
    response_model=ExecutionRunListResponse,
    summary="Paginated execution runs for authorized workspace admins",
)
async def list_runs(
    context: AdminContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    provider: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExecutionRunListResponse:
    acct = AccountingService(service._session)
    items, total = await acct.list_runs(
        context.workspace.id,
        start_at=start_at,
        end_at=end_at,
        project_id=project_id,
        provider=provider,
        status=status,
        limit=limit,
        offset=offset,
    )
    return ExecutionRunListResponse(
        items=[ExecutionRunSummary.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{workspace_id}/runs/{run_id}",
    response_model=ExecutionRunDetailResponse,
    summary="Detailed execution run and child spans (admin only)",
)
async def get_run_detail(
    run_id: uuid.UUID,
    context: AdminContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
) -> ExecutionRunDetailResponse:
    acct = AccountingService(service._session)
    detail = await acct.get_run_detail(context.workspace.id, run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Execution run not found")
    run, spans, _ = detail
    summary = ExecutionRunSummary.model_validate(run)
    return ExecutionRunDetailResponse(
        **summary.model_dump(),
        cancel_reason=run.cancel_reason,
        diagnostics=run.diagnostics,
        spans=[ExecutionSpanResponse.model_validate(s) for s in spans],
    )


@router.get(
    "/{workspace_id}/budget",
    response_model=WorkspaceBudgetResponse,
    summary="Read workspace budget, retention, and current month spend",
)
async def get_budget(
    context: AdminContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
) -> WorkspaceBudgetResponse:
    acct = AccountingService(service._session)
    budget = await acct.get_budget(context.workspace.id)
    spent, reserved = await acct.current_month_spend_and_reserved(
        context.workspace.id
    )
    return WorkspaceBudgetResponse(
        workspace_id=context.workspace.id,
        monthly_limit_usd=(
            float(budget.monthly_limit_usd)
            if budget and budget.monthly_limit_usd is not None
            else None
        ),
        alert_threshold_pct=budget.alert_threshold_pct if budget else 80,
        hard_stop=budget.hard_stop if budget else False,
        retention_days=budget.retention_days if budget else 90,
        last_alert_at=budget.last_alert_at if budget else None,
        current_month_spend_usd=float(spent),
        active_reserved_usd=float(reserved),
    )


@router.put(
    "/{workspace_id}/budget",
    response_model=WorkspaceBudgetResponse,
    summary="Update workspace budget, alert threshold, and retention",
)
async def update_budget(
    payload: WorkspaceBudgetRequest,
    context: AdminContext,
    service: Annotated[UsageService, Depends(get_usage_service)],
) -> WorkspaceBudgetResponse:
    acct = AccountingService(service._session)
    budget = await acct.upsert_budget(
        context.workspace.id,
        monthly_limit_usd=payload.monthly_limit_usd,
        alert_threshold_pct=payload.alert_threshold_pct,
        hard_stop=payload.hard_stop,
        retention_days=payload.retention_days,
    )
    await service._session.commit()
    spent, reserved = await acct.current_month_spend_and_reserved(
        context.workspace.id
    )
    return WorkspaceBudgetResponse(
        workspace_id=context.workspace.id,
        monthly_limit_usd=(
            float(budget.monthly_limit_usd)
            if budget.monthly_limit_usd is not None
            else None
        ),
        alert_threshold_pct=budget.alert_threshold_pct,
        hard_stop=budget.hard_stop,
        retention_days=budget.retention_days,
        last_alert_at=budget.last_alert_at,
        current_month_spend_usd=float(spent),
        active_reserved_usd=float(reserved),
    )
