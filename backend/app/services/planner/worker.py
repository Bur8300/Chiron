"""Worker registration for `weekly_planning` jobs (WBS-6.3, deployment.md §8)."""

from datetime import datetime

from app.ai.gateway import ConfigError, get_gateway
from app.db.models import Job
from app.services.planner.service import run_weekly_planning
from app.services.planner.steps_ai import CompleteGateway
from app.services.portal.adapter import MockPortal, PortalAdapter
from app.worker import runner


def _default_portal() -> PortalAdapter | None:
    return MockPortal("setup")


def _default_gateway() -> CompleteGateway | None:
    try:
        return get_gateway()
    except ConfigError:
        return None


async def handle_weekly_planning(job: Job, deadline: datetime | None) -> None:
    overall_deadline = deadline or (
        (job.started_at + runner.LOST_WORKER_LIMIT) if job.started_at else None
    )
    await run_weekly_planning(
        job_id=job.id,
        portal=_default_portal(),
        gateway=_default_gateway(),
        deadline=overall_deadline,
    )


runner.HANDLERS["weekly_planning"] = handle_weekly_planning
