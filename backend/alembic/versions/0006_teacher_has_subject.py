"""Each teacher has a subject (WBS-2.3, review of PR #124). See docs/design/database.md.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-14

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema. It fails if a teacher has no subject."""
    op.create_check_constraint(
        op.f("ck_users_teacher_has_subject"), "users", "role <> 'teacher' OR subject_id IS NOT NULL"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_users_teacher_has_subject"), "users", type_="check")
