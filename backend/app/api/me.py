"""The logged-in user: the `me` operations of the contract (WBS-2.3, WBS-6.3, FR-06, FR-37)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.ai.gateway import Gateway, get_gateway
from app.api.deps import CurrentUser, Session, Student
from app.db.models import Subject
from app.services.planner import rules as planner_rules
from app.services.planner import service as planner_service

router = APIRouter(prefix="/api/v1/me", tags=["me"])


class SubjectOut(BaseModel):
    """Contract schema `Subject`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class UserOut(BaseModel):
    """Contract schema `User`."""

    id: uuid.UUID
    portal_id: str
    full_name: str
    role: Literal["student", "teacher", "administrator"]
    subject: SubjectOut | None = None


class TokenBudgetOut(BaseModel):
    """Contract schema `TokenBudget`."""

    model_config = ConfigDict(from_attributes=True)

    used_tokens: int
    limit_tokens: int
    resets_at: datetime


class StudyPreferencesRequest(BaseModel):
    """Contract schema `StudyPreferencesRequest`."""

    weekly_hour_cap: int = Field(
        ge=planner_rules.MIN_WEEKLY_HOUR_CAP,
        le=planner_rules.MAX_WEEKLY_HOUR_CAP,
    )


class StudyPreferencesOut(BaseModel):
    """Contract schema `StudyPreferences`."""

    weekly_hour_cap: int = Field(
        ge=planner_rules.MIN_WEEKLY_HOUR_CAP,
        le=planner_rules.MAX_WEEKLY_HOUR_CAP,
    )


@router.get("", response_model=UserOut, response_model_exclude_none=True)
async def get_me(user: CurrentUser, session: Session) -> UserOut:
    subject = await session.get(Subject, user.subject_id) if user.subject_id else None
    return UserOut(
        id=user.id,
        portal_id=user.portal_id,
        full_name=f"{user.first_name} {user.last_name}",
        role=user.role,
        subject=SubjectOut.model_validate(subject) if subject else None,
    )


@router.get("/token-usage", response_model=TokenBudgetOut)
async def get_my_token_usage(
    student: Student, session: Session, gateway: Annotated[Gateway, Depends(get_gateway)]
) -> TokenBudgetOut:
    # Give the connection back to the pool. The gateway uses its own short session, so without
    # this commit each request holds one connection and waits for a second one (deployment.md,
    # section 4). Do not use `session` below this line.
    await session.commit()
    return TokenBudgetOut.model_validate(await gateway.monthly_usage(student.id))


@router.get("/study-preferences", response_model=StudyPreferencesOut)
async def get_study_preferences(student: Student) -> StudyPreferencesOut:
    return StudyPreferencesOut(weekly_hour_cap=student.weekly_hour_cap)


@router.put("/study-preferences", response_model=StudyPreferencesOut)
async def update_study_preferences(
    body: StudyPreferencesRequest,
    student: Student,
    session: Session,
) -> dict[str, int]:
    return await planner_service.update_study_preferences(
        session, student.id, weekly_hour_cap=body.weekly_hour_cap
    )
