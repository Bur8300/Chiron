"""Number of selected sources of a summary or quiz (WBS-5.3, summary-quiz.md 1.2 rule 2).

`summary_sources` and `quiz_sources` delete their row when the student deletes a source. The
retry compares the ready sources that are left with this number, so a summary of {A, B} does
not run again with B alone after A is deleted.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (("summaries", "summary_sources", "summary_id"), ("quizzes", "quiz_sources", "quiz_id"))


def upgrade() -> None:
    """Upgrade schema."""
    for table, links, key in TABLES:
        op.add_column(table, sa.Column("source_count", sa.SmallInteger(), nullable=True))
        # Existing rows: the links that are left. A row with no link left gets 1, so a retry
        # still finds a missing source.
        op.execute(
            f"UPDATE {table} SET source_count = GREATEST(1, "
            f"(SELECT count(*) FROM {links} WHERE {links}.{key} = {table}.id))"
        )
        op.alter_column(table, "source_count", nullable=False)
        op.create_check_constraint(
            op.f(f"ck_{table}_source_count_positive"), table, "source_count >= 1"
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table, _, _ in TABLES:
        op.drop_column(table, "source_count")
