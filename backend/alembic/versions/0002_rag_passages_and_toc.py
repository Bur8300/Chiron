"""Short passages and the table of contents of a source (WBS-4.1). See docs/design/rag.md.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "passages",
        sa.Column("is_short", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_table(
        "source_toc_entries",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.CheckConstraint("level >= 1", name=op.f("ck_source_toc_entries_level_positive")),
        sa.CheckConstraint("page >= 1", name=op.f("ck_source_toc_entries_page_positive")),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_source_toc_entries_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_toc_entries")),
        sa.UniqueConstraint(
            "source_id", "position", name=op.f("uq_source_toc_entries_source_id_position")
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("source_toc_entries")
    op.drop_column("passages", "is_short")
