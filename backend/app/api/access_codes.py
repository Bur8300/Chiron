"""Teachers and administrators issue one-time codes (#183, FR-02, FR-07)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, model_validator

from app.api.deps import Session, require_role
from app.api.problems import ProblemError
from app.db.models import User
from app.services.auth import codes

router = APIRouter(prefix="/api/v1/users", tags=["admin"])

Staff = Annotated[User, Depends(require_role("teacher", "administrator"))]


class AccessCodeRequest(BaseModel):
    purpose: codes.Purpose


class BulkAccessCodesRequest(AccessCodeRequest):
    class_id: uuid.UUID | None = None
    user_ids: Annotated[list[uuid.UUID], Field(min_length=1)] | None = None

    @model_validator(mode="after")
    def one_target(self) -> "BulkAccessCodesRequest":
        if (self.class_id is None) == (self.user_ids is None):
            raise ValueError("Give class_id or user_ids, not both.")
        if self.user_ids and len(set(self.user_ids)) != len(self.user_ids):
            raise ValueError("user_ids has a user two times.")
        return self


class IssuedAccessCode(BaseModel):
    user_id: uuid.UUID
    portal_id: str
    full_name: str
    purpose: codes.Purpose
    code: str
    expires_at: datetime


async def _issue(
    session: Session, response: Response, staff: User, users: list[User], purpose: codes.Purpose
) -> list[IssuedAccessCode]:
    issued = await codes.issue(session, users, purpose, staff.id)
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return [
        IssuedAccessCode(
            user_id=user.id,
            portal_id=user.portal_id,
            full_name=f"{user.first_name} {user.last_name}",
            purpose=purpose,
            code=code,
            expires_at=expires_at,
        )
        for user, code, expires_at in issued
    ]


@router.post("/access-codes/bulk", response_model=list[IssuedAccessCode], status_code=201)
async def create_bulk_access_codes(
    body: BulkAccessCodesRequest, staff: Staff, response: Response, session: Session
) -> list[IssuedAccessCode]:
    query = codes.users_in_scope(staff)
    if body.class_id is not None:
        query = query.where(User.class_id == body.class_id)
    else:
        query = query.where(User.id.in_(body.user_ids or []))
    # Only users who can use the code. An activation code does nothing for an active account.
    inactive = User.password_hash.is_(None)
    query = query.where(inactive if body.purpose == "activation" else ~inactive)
    users = list(await session.scalars(query))
    return await _issue(session, response, staff, users, body.purpose)


@router.post("/{user_id}/access-codes", response_model=IssuedAccessCode, status_code=201)
async def create_access_code(
    user_id: uuid.UUID,
    body: AccessCodeRequest,
    staff: Staff,
    response: Response,
    session: Session,
) -> IssuedAccessCode:
    users = list(await session.scalars(codes.users_in_scope(staff).where(User.id == user_id)))
    if users and (body.purpose == "activation") == (users[0].password_hash is not None):
        if body.purpose == "activation":
            raise ProblemError(409, "account_already_active", "Bu hesap zaten etkin.")
        raise ProblemError(409, "account_not_active", "Bu hesap henüz etkinleştirilmedi.")
    issued = await _issue(session, response, staff, users, body.purpose)
    if not issued:
        # The same answer for a person outside the scope and for an unknown ID.
        raise ProblemError(404, "not_found", "Kullanıcı bulunamadı.")
    return issued[0]
