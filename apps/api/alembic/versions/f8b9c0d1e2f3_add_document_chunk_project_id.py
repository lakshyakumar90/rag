"""Add missing project_id column to document_chunks."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "f8b9c0d1e2f3"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "document_chunks",
        sa.Column(
            "project_id",
            UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_document_chunks_project_id",
        "document_chunks",
        ["project_id"],
    )
    op.execute(
        sa.text(
            "UPDATE document_chunks dc SET project_id = d.project_id "
            "FROM documents d WHERE dc.document_id = d.id AND d.project_id IS NOT NULL"
        )
    )


def downgrade() -> None:
    op.drop_index("ix_document_chunks_project_id", table_name="document_chunks")
    op.drop_column("document_chunks", "project_id")
