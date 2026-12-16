"""The logged-in user: getMe in the contract (WBS-2.3, FR-06)."""

import uuid
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.api.deps import CurrentUser, Session
from app.db.models import Subject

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
