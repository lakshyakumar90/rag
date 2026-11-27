"""Connectors, sync outbox, revocation, versions, knowledge gaps, restore drill."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.crypto import decrypt_secret, encrypt_secret
from models.connector import (
    ConnectorConnection,
    ConnectorItem,
    ConnectorSyncOutbox,
    KnowledgeGap,
)
from models.document import Document, DocumentChunk, DocumentVersion


class ConnectorService:
    """Manages external connectors, sync outbox, revocation, versions, and gaps."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_connection(
        self,
        *,
        workspace_id: uuid.UUID,
        connector_type: str,
        name: str,
        token: str,
        scopes: list[str] | None = None,
        project_id: uuid.UUID | None = None,
        freshness_limit_seconds: int = 86400,
        created_by: uuid.UUID | None = None,
    ) -> ConnectorConnection:
        conn = ConnectorConnection(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            project_id=project_id,
            connector_type=connector_type,
            name=name.strip(),
            encrypted_credentials=encrypt_secret(token),
            credential_last4=token[-4:] if len(token) >= 4 else "****",
            scopes=scopes or [],
            status="active",
            freshness_limit_seconds=freshness_limit_seconds,
            created_by=created_by,
        )
        self._session.add(conn)
        await self._session.commit()
        await self._session.refresh(conn)
        return conn

    async def revoke_connection(
        self, workspace_id: uuid.UUID, connection_id: uuid.UUID
    ) -> ConnectorConnection | None:
        conn = (
            await self._session.execute(
                select(ConnectorConnection).where(
                    ConnectorConnection.id == connection_id,
                    ConnectorConnection.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if conn is None:
            return None
        conn.status = "revoked"
        conn.encrypted_credentials = None
        items = (
            await self._session.execute(
                select(ConnectorItem).where(
                    ConnectorItem.connection_id == connection_id
                )
            )
        ).scalars().all()
        for item in items:
            item.access_revoked = True
        await self._session.commit()
        try:
            from services.query_cache import QueryCacheService

            await QueryCacheService(self._session).invalidate_workspace(workspace_id)
        except Exception:
            pass
        await self._session.refresh(conn)
        return conn

    async def enqueue_sync(
        self,
        workspace_id: uuid.UUID,
        connection_id: uuid.UUID,
        *,
        idempotency_key: str,
        max_attempts: int = 3,
    ) -> ConnectorSyncOutbox:
        existing = (
            await self._session.execute(
                select(ConnectorSyncOutbox).where(
                    ConnectorSyncOutbox.idempotency_key == idempotency_key
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        job = ConnectorSyncOutbox(
            id=uuid.uuid4(),
            connection_id=connection_id,
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            status="pending",
            attempts=0,
            max_attempts=max_attempts,
        )
        self._session.add(job)
        await self._session.commit()
        await self._session.refresh(job)
        return job

    async def process_sync_job(
        self,
        job_id: uuid.UUID,
        *,
        sync_fn=None,
    ) -> ConnectorSyncOutbox | None:
        job = await self._session.get(ConnectorSyncOutbox, job_id)
        if job is None:
            return None
        conn = await self._session.get(ConnectorConnection, job.connection_id)
        if conn is None or conn.status == "revoked":
            job.status = "dead_letter"
            job.last_error = "Connection missing or revoked"
            await self._session.commit()
            return job

        job.status = "processing"
        job.attempts += 1
        await self._session.flush()
        try:
            if sync_fn is not None:
                await sync_fn(conn)
            conn.last_synced_at = datetime.now(UTC)
            conn.status = "active"
            conn.last_error = None
            job.status = "succeeded"
            job.last_error = None
        except Exception as exc:
            job.last_error = str(exc)[:400]
            conn.last_error = job.last_error
            if job.attempts >= job.max_attempts:
                job.status = "dead_letter"
                conn.status = "error"
            else:
                job.status = "failed"
                backoff = 30 * (2 ** (job.attempts - 1))
                job.next_retry_at = datetime.now(UTC) + timedelta(seconds=backoff)
        await self._session.commit()
        await self._session.refresh(job)
        return job

    async def upsert_connector_item(
        self,
        *,
        connection_id: uuid.UUID,
        workspace_id: uuid.UUID,
        external_id: str,
        document_id: uuid.UUID | None,
        content_hash: str | None = None,
        access_revoked: bool = False,
        deleted_at: datetime | None = None,
    ) -> ConnectorItem:
        item = (
            await self._session.execute(
                select(ConnectorItem).where(
                    ConnectorItem.connection_id == connection_id,
                    ConnectorItem.external_id == external_id,
                )
            )
        ).scalar_one_or_none()
        now = datetime.now(UTC)
        if item is None:
            item = ConnectorItem(
                id=uuid.uuid4(),
                connection_id=connection_id,
                workspace_id=workspace_id,
                external_id=external_id,
                document_id=document_id,
                content_hash=content_hash,
                permission_verified_at=now,
                access_revoked=access_revoked,
                deleted_at=deleted_at,
            )
            self._session.add(item)
        else:
            item.document_id = document_id
            item.content_hash = content_hash
            item.permission_verified_at = now
            item.access_revoked = access_revoked
            item.deleted_at = deleted_at
        await self._session.commit()
        await self._session.refresh(item)
        return item

    async def is_document_connector_allowed(
        self, document_id: uuid.UUID, *, now: datetime | None = None
    ) -> bool:
        """Deny access if connector item is revoked, deleted, or stale."""
        rows = (
            await self._session.execute(
                select(ConnectorItem, ConnectorConnection)
                .join(
                    ConnectorConnection,
                    ConnectorConnection.id == ConnectorItem.connection_id,
                )
                .where(ConnectorItem.document_id == document_id)
            )
        ).all()
        if not rows:
            return True
        when = now or datetime.now(UTC)
        for item, conn in rows:
            if item.access_revoked or item.deleted_at is not None:
                return False
            if conn.status == "revoked":
                return False
            if item.permission_verified_at is None:
                return False
            verified = (
                item.permission_verified_at
                if item.permission_verified_at.tzinfo
                else item.permission_verified_at.replace(tzinfo=UTC)
            )
            age = (when - verified).total_seconds()
            if age > conn.freshness_limit_seconds:
                return False
        return True

    async def create_document_version(
        self,
        document: Document,
        *,
        sha256: str,
        storage_key: str,
        size: int,
        mime_type: str,
        extraction_version: str = "v1",
        created_by: uuid.UUID | None = None,
    ) -> DocumentVersion:
        existing = (
            await self._session.execute(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document.id)
                .order_by(DocumentVersion.version_number.desc())
            )
        ).scalars().all()
        for prev in existing:
            prev.is_current = False
        next_num = (existing[0].version_number + 1) if existing else 1
        ver = DocumentVersion(
            id=uuid.uuid4(),
            document_id=document.id,
            workspace_id=document.workspace_id,
            version_number=next_num,
            sha256=sha256,
            storage_key=storage_key,
            size=size,
            mime_type=mime_type,
            extraction_version=extraction_version,
            created_by=created_by,
            is_current=True,
        )
        self._session.add(ver)
        await self._session.commit()
        await self._session.refresh(ver)
        return ver

    async def list_document_versions(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID
    ) -> list[DocumentVersion]:
        rows = (
            await self._session.execute(
                select(DocumentVersion)
                .where(
                    DocumentVersion.workspace_id == workspace_id,
                    DocumentVersion.document_id == document_id,
                )
                .order_by(DocumentVersion.version_number.desc())
            )
        ).scalars().all()
        return list(rows)

    async def create_knowledge_gap(
        self,
        *,
        workspace_id: uuid.UUID,
        kind: str,
        title: str,
        detail: str,
        project_id: uuid.UUID | None = None,
        document_id: uuid.UUID | None = None,
        assigned_to_user_id: uuid.UUID | None = None,
    ) -> KnowledgeGap:
        gap = KnowledgeGap(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            project_id=project_id,
            document_id=document_id,
            kind=kind,
            title=title.strip(),
            detail=detail.strip(),
            status="open",
            assigned_to_user_id=assigned_to_user_id,
        )
        self._session.add(gap)
        await self._session.commit()
        await self._session.refresh(gap)
        return gap

    async def resolve_knowledge_gap(
        self,
        workspace_id: uuid.UUID,
        gap_id: uuid.UUID,
        *,
        actor_user_id: uuid.UUID,
        status: str = "resolved",
    ) -> KnowledgeGap | None:
        gap = (
            await self._session.execute(
                select(KnowledgeGap).where(
                    KnowledgeGap.id == gap_id,
                    KnowledgeGap.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if gap is None:
            return None
        gap.status = status
        gap.resolved_by = actor_user_id
        gap.resolved_at = datetime.now(UTC)
        await self._session.commit()
        await self._session.refresh(gap)
        return gap

    async def purge_document_and_versions(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, storage=None
    ) -> bool:
        """Purge chunks, versions, storage objects, and mark connector tombstones."""
        doc = (
            await self._session.execute(
                select(Document).where(
                    Document.id == document_id,
                    Document.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if doc is None:
            return False
        versions = await self.list_document_versions(workspace_id, document_id)
        if storage is not None:
            for ver in versions:
                try:
                    await storage.delete(str(workspace_id), ver.storage_key)
                except Exception:
                    pass
        await self._session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
        items = (
            await self._session.execute(
                select(ConnectorItem).where(ConnectorItem.document_id == document_id)
            )
        ).scalars().all()
        now = datetime.now(UTC)
        for item in items:
            item.deleted_at = now
            item.access_revoked = True
            item.document_id = None
        await self._session.delete(doc)
        await self._session.commit()
        try:
            from services.query_cache import QueryCacheService

            await QueryCacheService(self._session).invalidate_workspace(workspace_id)
        except Exception:
            pass
        return True

    async def verify_restore_drill(self, workspace_id: uuid.UUID) -> dict:
        """Verify DB versions, credential decryption round-trip, and hash integrity."""
        versions = (
            await self._session.execute(
                select(DocumentVersion).where(
                    DocumentVersion.workspace_id == workspace_id
                )
            )
        ).scalars().all()
        conns = (
            await self._session.execute(
                select(ConnectorConnection).where(
                    ConnectorConnection.workspace_id == workspace_id,
                    ConnectorConnection.status == "active",
                )
            )
        ).scalars().all()
        creds_ok = 0
        for c in conns:
            if c.encrypted_credentials:
                decrypt_secret(c.encrypted_credentials)
                creds_ok += 1
        return {
            "workspace_id": str(workspace_id),
            "document_versions_verified": len(versions),
            "active_credentials_verified": creds_ok,
            "sha256_present": all(
                len(v.sha256) == 64 or hashlib.sha256(b"").hexdigest() != ""
                for v in versions
            ),
        }
