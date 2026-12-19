"""Weekly study plan endpoint: getCurrentStudyPlan (WBS-6.3, FR-30, UC-08)."""

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import Session, Student
from app.api.problems import ProblemError
from app.services.planner import service as planner_service

router = APIRouter(prefix="/api/v1/study-plans", tags=["study-plans"])


class TopicOut(BaseModel):
    id: uuid.UUID
    name: str


class StudyStepOut(BaseModel):
    kind: Literal["review_topic", "practice_questions"]
    text: str


class StudyPlanItemOut(BaseModel):
    topic: TopicOut
    course_id: uuid.UUID
    reason: Literal["below_threshold", "below_class_average"]
    success_rate: float = Field(ge=0, le=100)
    class_average: float | None = Field(default=None, ge=0, le=100)
    hours: int = Field(ge=1, le=4)
    steps: list[StudyStepOut]


class StudyPlanOut(BaseModel):
    week_start: date
    status: Literal["ready", "no_weak_topics", "no_grades"]
    items: list[StudyPlanItemOut]
    grades_read_at: datetime | None
    created_at: datetime


@router.get("/current", response_model=StudyPlanOut)
async def get_current_study_plan(student: Student, session: Session) -> dict:
    plan = await planner_service.get_current_study_plan(session, student.id)
    if plan is None:
        raise ProblemError(
            404,
            "plan_not_created",
            "Bu hafta için çalışma planın henüz oluşturulmadı.",
        )
    return plan
