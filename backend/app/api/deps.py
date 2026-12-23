"""Shared dependencies of the endpoints: session, user, role and course (WBS-2.3)."""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.problems import ProblemError
from app.db.models import Course, TeachingAssignment, User
from app.db.session import get_session
from app.services.auth.sessions import read_access_token

Session = Annotated[AsyncSession, Depends(get_session)]
_Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


async def get_current_user(credentials: _Bearer, session: Session) -> User:
    """The logged-in user. The database gives the role on every call (NFR-03)."""
    user_id = read_access_token(credentials.credentials) if credentials else None
    user = await session.get(User, user_id) if user_id else None
    if user is None:
        raise ProblemError(
            401, "unauthorized", "Lütfen giriş yap.", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: str) -> Callable[[User], Awaitable[User]]:
    """The logged-in user, if the role is in `x-roles` of the contract. Otherwise 403 (FR-06).

    Use it as `Annotated[User, Depends(require_role("teacher", "administrator"))]`.
    """

    async def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise ProblemError(403, "forbidden", "Bu işlem için yetkin yok.")
        return user

    return check


Student = Annotated[User, Depends(require_role("student"))]
Teacher = Annotated[User, Depends(require_role("teacher"))]


async def get_own_course(course_id: uuid.UUID, user: Student, session: Session) -> Course:
    """`x-access: own` for a course: the class of the student takes the course."""
    course = await session.scalar(
        select(Course)
        .join(TeachingAssignment)
        .where(Course.id == course_id, TeachingAssignment.class_id == user.class_id)
    )
    if course is None:
        raise ProblemError(404, "not_found", "Ders bulunamadı.")
    return course


OwnCourse = Annotated[Course, Depends(get_own_course)]
