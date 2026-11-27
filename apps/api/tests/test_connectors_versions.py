"""Tests for Phase 5: document versions, connectors, revocation, gaps, and purge."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from models import Document, DocumentStatus, User, Workspace
from services.connectors import ConnectorService
from services.document_access import DocumentAccessService


async def _mk_ws_doc(session) -> tuple[Workspace, User, Document]:
    user = User(
        id=uuid.uuid4(),
        email=f"c-{uuid.uuid4().hex[:6]}@ex.com",
        password_hash="x",
    )
    session.add(user)
    await session.flush()
    ws = Workspace(
        id=uuid.uuid4(),
        name="Conn WS",
        slug=f"conn-{uuid.uuid4().hex[:6]}",
        created_by=user.id,
    )
    session.add(ws)
    await session.flush()
    doc = Document(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        uploaded_by=user.id,
        filename="synced.md",
        mime_type="text/markdown",
        size=100,
        sha256="d" * 64,
        storage_key=f"{ws.id}/synced.md",
        status=DocumentStatus.READY,
    )
    session.add(doc)
    await session.commit()
    return ws, user, doc


@pytest.mark.asyncio
async def test_document_versions_and_restore_drill(
    session_factory, master_key
) -> None:
    async with session_factory() as session:
        ws, user, doc = await _mk_ws_doc(session)
        svc = ConnectorService(session)
        v1 = await svc.create_document_version(
            doc,
            sha256="1" * 64,
            storage_key=f"{ws.id}/v1",
            size=100,
            mime_type="text/markdown",
            created_by=user.id,
        )
        v2 = await svc.create_document_version(
            doc,
            sha256="2" * 64,
            storage_key=f"{ws.id}/v2",
            size=120,
            mime_type="text/markdown",
            created_by=user.id,
        )
        assert v1.version_number == 1
        assert v2.version_number == 2
        versions = await svc.list_document_versions(ws.id, doc.id)
        assert [v.version_number for v in versions] == [2, 1]
        assert versions[0].is_current is True
        assert versions[1].is_current is False

        drill = await svc.verify_restore_drill(ws.id)
        assert drill["document_versions_verified"] == 2
        assert drill["sha256_present"] is True


@pytest.mark.asyncio
async def test_connector_revocation_freshness_and_dead_letter(
    session_factory, master_key
) -> None:
    async with session_factory() as session:
        ws, user, doc = await _mk_ws_doc(session)
        svc = ConnectorService(session)
        access = DocumentAccessService(session)

        conn = await svc.create_connection(
            workspace_id=ws.id,
            connector_type="github",
            name="Org Repo",
            token="ghp_supersecrettoken1234",
            scopes=["repo:read"],
            freshness_limit_seconds=3600,
            created_by=user.id,
        )
        assert conn.credential_last4 == "1234"
        assert "ghp_supersecrettoken" not in (conn.encrypted_credentials or "")

        item = await svc.upsert_connector_item(
            connection_id=conn.id,
            workspace_id=ws.id,
            external_id="repo/readme.md",
            document_id=doc.id,
            content_hash="abc",
        )
        assert await access.can_access(ws.id, user.id, "member", doc.id) is True

        # Stale permission_verified_at beyond freshness_limit_seconds denies access.
        item.permission_verified_at = datetime.now(UTC) - timedelta(hours=2)
        await session.commit()
        assert await access.can_access(ws.id, user.id, "member", doc.id) is False

        # Refresh permission -> allowed again.
        item.permission_verified_at = datetime.now(UTC)
        await session.commit()
        assert await access.can_access(ws.id, user.id, "member", doc.id) is True

        # Revoking connection immediately blocks local access and clears credentials.
        revoked = await svc.revoke_connection(ws.id, conn.id)
        assert revoked is not None
        assert revoked.status == "revoked"
        assert revoked.encrypted_credentials is None
        assert await access.can_access(ws.id, user.id, "member", doc.id) is False
        assert doc.id not in (
            await access.visible_document_ids(ws.id, user.id, "member") or []
        )

        # Outbox idempotency + dead-lettering.
        conn2 = await svc.create_connection(
            workspace_id=ws.id,
            connector_type="google_drive",
            name="Team Drive",
            token="ya29_token_5678",
            created_by=user.id,
        )
        j1 = await svc.enqueue_sync(
            ws.id, conn2.id, idempotency_key="sync:1", max_attempts=2
        )
        j2 = await svc.enqueue_sync(
            ws.id, conn2.id, idempotency_key="sync:1", max_attempts=2
        )
        assert j1.id == j2.id

        async def failing_sync(_c):
            raise RuntimeError("Upstream 503")

        await svc.process_sync_job(j1.id, sync_fn=failing_sync)
        assert j1.status == "failed"
        await svc.process_sync_job(j1.id, sync_fn=failing_sync)
        assert j1.status == "dead_letter"


@pytest.mark.asyncio
async def test_knowledge_gap_and_purge_propagation(session_factory) -> None:
    async with session_factory() as session:
        ws, user, doc = await _mk_ws_doc(session)
        svc = ConnectorService(session)

        gap = await svc.create_knowledge_gap(
            workspace_id=ws.id,
            kind="staleness",
            title="Outdated SLA",
            detail="Document review_due_at passed.",
            document_id=doc.id,
        )
        resolved = await svc.resolve_knowledge_gap(
            ws.id, gap.id, actor_user_id=user.id
        )
        assert resolved is not None
        assert resolved.status == "resolved"

        deleted_calls: list[str] = []

        class FakeStorage:
            async def delete(self, ws_id: str, key: str) -> None:
                deleted_calls.append(key)

        await svc.create_document_version(
            doc,
            sha256="9" * 64,
            storage_key=doc.storage_key,
            size=100,
            mime_type="text/markdown",
        )
        purged = await svc.purge_document_and_versions(
            ws.id, doc.id, storage=FakeStorage()
        )
        assert purged is True
        assert doc.storage_key in deleted_calls
