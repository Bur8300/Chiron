"""Activation, password reset, login, token refresh and logout (WBS-2.3, FR-02 to FR-05, FR-40)."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Request, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import select, update

from app.api.deps import Session
from app.api.problems import ProblemError, problem_response
from app.db.models import User
from app.services.auth import codes, passwords, rate_limit, sessions
from app.services.portal import setup

PREFIX = "/api/v1/auth"
COOKIE = "chiron_refresh"
MAX_PASSWORD_LENGTH = 128

router = APIRouter(prefix=PREFIX, tags=["auth"])

RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE)]
# PostgreSQL does not accept a NUL character in a text.
PortalId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00-\x1f\x7f]+$")
]


def _unicode(text: str) -> str:
    """JSON can have half of a surrogate pair. It has no bytes, so a hash is not possible."""
    text.encode()  # UnicodeEncodeError is a ValueError, so the answer is 422.
    return text


class LoginRequest(BaseModel):
    portal_id: PortalId
    password: Annotated[str, AfterValidator(_unicode), AfterValidator(passwords.normalize)]
    client: Literal["web", "mobile"] = "mobile"


# Longer than the format, because people can type spaces. A code has 8 characters.
Code = Annotated[str, AfterValidator(_unicode), Field(max_length=64)]


class NewPasswordRequest(LoginRequest):
    password: Annotated[
        str,
        AfterValidator(_unicode),
        AfterValidator(passwords.normalize),
        Field(min_length=8, max_length=MAX_PASSWORD_LENGTH),
    ]


class ActivateRequest(NewPasswordRequest):
    activation_code: Code


class ResetPasswordRequest(NewPasswordRequest):
    reset_code: Code


class RefreshRequest(BaseModel):
    refresh_token: Annotated[str, AfterValidator(_unicode)]


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = int(sessions.ACCESS_TOKEN_LIFETIME.total_seconds())


def _token_pair(response: Response, user: User, refresh_token: str, *, web: bool) -> TokenPair:
    response.headers["Cache-Control"] = "no-store"
    pair = TokenPair(access_token=sessions.create_access_token(user))
    if web:
        response.set_cookie(
            COOKIE,
            refresh_token,
            max_age=int(sessions.REFRESH_TOKEN_LIFETIME.total_seconds()),
            path=PREFIX,
            secure=True,
            httponly=True,
            samesite="strict",
        )
    else:
        pair.refresh_token = refresh_token
    return pair


async def too_many_attempts(request: Request, error: rate_limit.TooManyAttempts) -> Response:
    problem = ProblemError(
        429,
        "too_many_attempts",
        "Çok fazla deneme yaptın. Lütfen biraz sonra tekrar dene.",
        headers={"Retry-After": str(error.retry_after)},
    )
    return await problem_response(request, problem)


async def _log_in(
    body: LoginRequest,
    response: Response,
    session: Session,
    user: User,
    password_hash: str | None,
) -> TokenPair | None:
    """Start the session of a checked user. None: the password changed in the meantime."""
    if user.role == "student":
        await setup.read_student_grades(session, user)  # FR-11, UC-01 step 4 and E3
    token = await sessions.start(session, user, password_hash)
    if token is None:
        return None
    await rate_limit.reset(body.portal_id)
    return _token_pair(response, user, token, web=body.client == "web")


async def _set_password(
    body: NewPasswordRequest,
    code: str,
    purpose: codes.Purpose,
    request: Request,
    session: Session,
) -> User | None:
    """Set the password with a one-time code, without a commit. None: the code does not work."""
    await rate_limit.check_ip(rate_limit.client_ip(request))
    if passwords.is_weak(body.password, body.portal_id):
        raise ProblemError(
            422, "weak_password", "Bu şifre kolay tahmin edilir. Lütfen başka bir şifre seç."
        )
    await rate_limit.count_attempt(body.portal_id)
    found = await codes.find(session, body.portal_id, code, purpose)
    # Make the hash also for a wrong code, so that the time does not tell the difference.
    password_hash = await passwords.hash_password(body.password)
    if found is None:
        return None
    values = {"password_hash": password_hash}
    if purpose == "activation":
        values["activated_at"] = datetime.now(UTC)
        account = User.password_hash.is_(None)
    else:
        account = User.password_hash.is_not(None)
    # First the user, then the code: `codes.issue` locks them in the same order.
    user = await session.scalar(
        update(User).where(User.id == found.user_id, account).values(**values).returning(User)
    )
    # One statement checks and changes the code, so only one of two requests works.
    if user is None or not await codes.use(session, found.id):
        await session.rollback()
        return None
    return user


@router.post("/activate", response_model=TokenPair, response_model_exclude_none=True)
async def activate(
    body: ActivateRequest, request: Request, response: Response, session: Session
) -> TokenPair:
    user = await _set_password(body, body.activation_code, "activation", request, session)
    pair = user and await _log_in(body, response, session, user, user.password_hash)
    if not pair:
        raise ProblemError(
            400,
            "activation_failed",
            "Hesap etkinleştirilemedi. Bilgiler yanlış veya kodun süresi dolmuş olabilir.",
        )
    return pair


@router.post("/reset-password", response_model=TokenPair, response_model_exclude_none=True)
async def reset_password(
    body: ResetPasswordRequest, request: Request, response: Response, session: Session
) -> TokenPair:
    user = await _set_password(body, body.reset_code, "password_reset", request, session)
    if user is not None:
        # Someone else can know the old password, so all devices must log in again.
        await sessions.revoke_all(session, user.id)
    pair = user and await _log_in(body, response, session, user, user.password_hash)
    if not pair:
        raise ProblemError(
            400,
            "activation_failed",
            "Şifre sıfırlanamadı. Bilgiler yanlış veya kodun süresi dolmuş olabilir.",
        )
    return pair


@router.post("/login", response_model=TokenPair, response_model_exclude_none=True)
async def login(
    body: LoginRequest, request: Request, response: Response, session: Session
) -> TokenPair:
    await rate_limit.check_ip(rate_limit.client_ip(request))
    await rate_limit.count_attempt(body.portal_id)
    user = await session.scalar(select(User).where(User.portal_id == body.portal_id))
    # Give the connection back. The hash is slow when a class logs in together.
    await session.commit()
    # No account has a longer password, so do not hash it.
    password_hash = user.password_hash if user else None
    correct = len(body.password) <= MAX_PASSWORD_LENGTH and await passwords.verify_password(
        body.password, password_hash
    )
    pair = None
    if user is not None and correct:
        pair = await _log_in(body, response, session, user, password_hash)
    if pair is None:
        raise ProblemError(401, "login_failed", "Portal numarası veya şifre yanlış.")
    return pair


@router.post("/refresh", response_model=TokenPair, response_model_exclude_none=True)
async def refresh(
    response: Response,
    session: Session,
    body: RefreshRequest | None = None,
    cookie: RefreshCookie = None,
) -> TokenPair:
    token = body.refresh_token if body else cookie
    result = await sessions.rotate(session, token) if token else None
    if result is None:
        raise ProblemError(401, "unauthorized", "Oturumun sona erdi. Lütfen tekrar giriş yap.")
    user, new_token = result
    return _token_pair(response, user, new_token, web=body is None)


@router.post("/logout", status_code=204)
async def logout(
    response: Response,
    session: Session,
    body: RefreshRequest | None = None,
    cookie: RefreshCookie = None,
) -> None:
    if token := body.refresh_token if body else cookie:
        await sessions.revoke_family(session, token)
    if body is None:
        response.delete_cookie(COOKIE, path=PREFIX, secure=True, httponly=True, samesite="strict")
