"""Source size limit of 32,000,000 bytes (team decision, 06.12.2026). See docs/design/rag.md.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_LIMIT = 20 * 1024 * 1024
NEW_LIMIT = 32_000_000


def _set_limit(limit: int) -> None:
    op.drop_constraint(op.f("ck_sources_size_limit"), "sources", type_="check")
    op.create_check_constraint(
        op.f("ck_sources_size_limit"), "sources", f"size_bytes > 0 AND size_bytes <= {limit}"
    )


def upgrade() -> None:
    """Upgrade schema."""
    _set_limit(NEW_LIMIT)


def downgrade() -> None:
    """Downgrade schema. It fails if a source is larger than the old limit."""
    _set_limit(OLD_LIMIT)
