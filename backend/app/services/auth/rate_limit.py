"""Rate limits of login and activation (access and privacy design, section 4).

Redis keeps the counters, and they expire by themselves. If Redis does not answer, the login
continues without a limit and the log has an error (docs/design/sessions.md, section 3.4).
"""

import hashlib
import logging
import os

from fastapi import Request
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

PORTAL_ID_ATTEMPTS = 5
PORTAL_ID_SECONDS = 15 * 60
IP_ATTEMPTS = 20
IP_SECONDS = 60

log = logging.getLogger(__name__)


class TooManyAttempts(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__(retry_after)
        self.retry_after = retry_after


def _connect() -> Redis:
    # Short time limits and no retry: a login must not wait for a broken Redis.
    return Redis.from_url(
        os.environ["REDIS_URL"],
        socket_connect_timeout=1,
        socket_timeout=1,
        retry=Retry(NoBackoff(), 0),
    )


def _portal_id_key(portal_id: str) -> str:
    # A hash, so that Redis has no personal data.
    return f"chiron:login:id:{hashlib.sha256(portal_id.encode()).hexdigest()}"


async def _count(key: str, limit: int, seconds: int, *, restart_at_limit: bool = False) -> None:
    """Count one attempt. Raise TooManyAttempts after `limit` attempts.

    It counts before the password check, so parallel requests cannot pass the limit.
    """
    try:
        async with _connect() as redis:
            async with redis.pipeline(transaction=True) as pipe:
                pipe.incr(key).expire(key, seconds, nx=True).ttl(key)
                count, _, ttl = await pipe.execute()
            if restart_at_limit and count == limit:
                await redis.expire(key, seconds)
    except RedisError:
        log.exception("Redis does not answer. The login has no rate limit now.")
        return
    if count > limit:
        raise TooManyAttempts(max(ttl, 1))


async def check_ip(ip: str) -> None:
    await _count(f"chiron:login:ip:{ip}", IP_ATTEMPTS, IP_SECONDS)


async def count_attempt(portal_id: str) -> None:
    """Call it before the password check. Call `reset` after a successful login."""
    await _count(
        _portal_id_key(portal_id), PORTAL_ID_ATTEMPTS, PORTAL_ID_SECONDS, restart_at_limit=True
    )


async def reset(portal_id: str) -> None:
    try:
        async with _connect() as redis:
            await redis.delete(_portal_id_key(portal_id))
    except RedisError:
        log.exception("Redis does not answer. The failed attempts of this login stay.")


def client_ip(request: Request) -> str:
    """The address of the client. Behind a proxy, the entry that the trusted proxy added.

    A client can write its own entries in `X-Forwarded-For`. They are at the left side.
    """
    proxies = int(os.environ.get("TRUSTED_PROXY_COUNT", "0"))
    # A proxy can add its own header line, so read all lines.
    header = ",".join(request.headers.getlist("x-forwarded-for"))
    entries = [entry.strip() for entry in header.split(",")]
    if proxies and len(entries) >= proxies and entries[-proxies]:
        return entries[-proxies]
    return request.client.host if request.client else "unknown"
