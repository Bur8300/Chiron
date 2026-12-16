"""Errors of the LLM gateway. `code` is the error code for the API (contract `Problem.code`)."""

from datetime import datetime


class GatewayError(Exception):
    code = "ai_unavailable"


class AiUnavailable(GatewayError):
    """All providers failed, or no provider is available (UC-11 E2, gateway design 4.4)."""

    def __init__(self, message: str = "No AI provider answered.") -> None:
        super().__init__(message)


class StreamInterrupted(AiUnavailable):
    """The stream stopped after the first part reached the student. No fallback (section 4.3)."""

    def __init__(self, message: str = "The AI answer stopped before the end.") -> None:
        super().__init__(message)


class ProviderBadRequest(GatewayError):
    """The provider refused the request with 400, for example the prompt is too long.

    The gateway does not try other providers (section 4.1). The API maps it to
    `ai_unavailable`, so the contract does not change. The generation code (WBS-5.3,
    WBS-5.4) catches this class to detect a prompt that is too long.
    """


class TokenLimitReached(GatewayError):
    """The student is at the monthly or the daily token limit (FR-37). No request is sent."""

    code = "token_limit_reached"

    def __init__(self, resets_at: datetime) -> None:
        super().__init__(f"Token limit reached. It resets at {resets_at.isoformat()}.")
        self.resets_at = resets_at
