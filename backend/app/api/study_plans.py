"""Weekly study plan endpoints: current, history, step checklist, and teacher notes (WBS-6.3)."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator

from app.api.deps import Session, Student, require_role
from app.api.problems import ProblemError
from app.db.models import User
from app.services.planner import rules as planner_rules
from app.services.planner import service as planner_service

router = APIRouter(prefix="/api/v1/study-plans", tags=["study-plans"])
teacher_router = APIRouter(prefix="/api/v1/teacher", tags=["teacher"])

Teacher = Annotated[User, Depends(require_role("teacher"))]


class TopicOut(BaseModel):
    id: uuid.UUID
    name: str


class StudyStepOut(BaseModel):
    id: uuid.UUID | None = None
    kind: Literal["review_topic", "practice_questions"]
    text: str
    completed_at: datetime | None = None


class StudyPlanItemOut(BaseModel):
    topic: TopicOut
    course_id: uuid.UUID
    reason: Literal["below_threshold", "below_class_average", "maintenance"]
    success_rate: float = Field(ge=0, le=100)
    class_average: float | None = Field(default=None, ge=0, le=100)
    hours: int = Field(ge=1, le=4)
    priority_rank: int | None = Field(default=None, ge=1)
    is_deferred: bool = False
    steps: list[StudyStepOut]


class StudyPlanNoteOut(BaseModel):
    id: uuid.UUID
    teacher_id: uuid.UUID
    teacher_name: str
    course_id: uuid.UUID
    topic_id: uuid.UUID | None = None
    week_start: date
    note_text: str
    created_at: datetime


class StudyPlanOut(BaseModel):
    week_start: date
    status: Literal["ready", "no_weak_topics", "no_grades"]
    plan_mode: Literal["remediation", "maintenance"] = "remediation"
    weekly_hour_cap: int = Field(
        default=planner_rules.DEFAULT_WEEKLY_HOUR_CAP,
        ge=planner_rules.MIN_WEEKLY_HOUR_CAP,
        le=planner_rules.MAX_WEEKLY_HOUR_CAP,
    )
    adherence_rate: float | None = Field(default=None, ge=0, le=100)
    items: list[StudyPlanItemOut]
    notes: list[StudyPlanNoteOut] = Field(default_factory=list)
    grades_read_at: datetime | None
    created_at: datetime


class StudyPlanPageOut(BaseModel):
    items: list[StudyPlanOut]
    next_cursor: str | None = None


class UpdateStudyStepRequest(BaseModel):
    completed: bool


class CreateStudyPlanNoteRequest(BaseModel):
    course_id: uuid.UUID
    topic_id: uuid.UUID | None = None
    week_start: date
    note_text: str = Field(min_length=1, max_length=500)

    @field_validator("note_text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("note_text must not be empty")
        return stripped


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


@router.get("", response_model=StudyPlanPageOut)
async def list_study_plans(
    student: Student,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> dict:
    return await planner_service.list_study_plans(session, student.id, limit=limit, cursor=cursor)


@router.patch("/steps/{step_id}", response_model=StudyStepOut)
async def update_study_plan_step(
    step_id: uuid.UUID,
    body: UpdateStudyStepRequest,
    student: Student,
    session: Session,
) -> dict:
    updated = await planner_service.update_study_plan_step(
        session, student.id, step_id, completed=body.completed
    )
    if updated is None:
        raise ProblemError(404, "not_found", "Çalışma adımı bulunamadı.")
    return updated


@teacher_router.post(
    "/students/{student_id}/study-plan-notes",
    response_model=StudyPlanNoteOut,
    status_code=201,
)
async def create_study_plan_note(
    student_id: uuid.UUID,
    body: CreateStudyPlanNoteRequest,
    teacher: Teacher,
    session: Session,
) -> dict:
    return await planner_service.create_study_plan_note(
        session,
        teacher,
        student_id,
        course_id=body.course_id,
        topic_id=body.topic_id,
        week_start=body.week_start,
        note_text=body.note_text,
    )
