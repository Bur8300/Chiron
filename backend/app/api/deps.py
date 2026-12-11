"""Shared dependencies of the endpoints."""

from app.api.problems import ProblemError
from app.db.models import User


async def get_current_user() -> User:
    """The logged-in user (`id`, `role`).

    ponytail: a stub until authentication exists (WBS-2.3, #55). It always answers 401.
    WBS-2.3 replaces the body and keeps the name, so the endpoints need no change.
    """
    raise ProblemError(
        401, "unauthorized", "Lütfen giriş yap.", headers={"WWW-Authenticate": "Bearer"}
    )
