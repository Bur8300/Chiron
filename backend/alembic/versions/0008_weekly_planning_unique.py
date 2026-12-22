"""One scheduled weekly_planning job per Istanbul week (WBS-6.3, deployment.md §8).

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


def upgrade() -> None:
    """Add nullable jobs.week_start with a partial unique index for scheduled weekly runs."""
    op.add_column("jobs", sa.Column("week_start", sa.Date(), nullable=True))
    op.create_check_constraint(
        op.f("ck_jobs_week_start_only_for_weekly_planning"),
        "jobs",
        "week_start IS NULL OR type = 'weekly_planning'",
    )
    op.create_index(
        "uq_jobs_weekly_planning_week",
        "jobs",
        ["week_start"],
        unique=True,
        postgresql_where=sa.text("type = 'weekly_planning' AND week_start IS NOT NULL"),
    )


def downgrade() -> None:
    """Remove jobs.week_start and its unique index."""
    op.drop_index("uq_jobs_weekly_planning_week", table_name="jobs")
    op.drop_constraint(op.f("ck_jobs_week_start_only_for_weekly_planning"), "jobs", type_="check")
    op.drop_column("jobs", "week_start")
