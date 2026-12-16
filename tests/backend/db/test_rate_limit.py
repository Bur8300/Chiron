"""Tests of the login rate limits (WBS-2.3, access and privacy design, section 4)."""

import asyncio
from types import SimpleNamespace

import pytest
from redis import Redis
from starlette.datastructures import Headers

from app.services.auth import rate_limit
from app.services.auth.rate_limit import TooManyAttempts

PORTAL_ID = "OGR-1001"


def attempts(portal_id: str, count: int) -> list:
    """The results of parallel attempts: None, or the error."""

    async def go() -> list:
        calls = [rate_limit.count_attempt(portal_id) for _ in range(count)]
        return await asyncio.gather(*calls, return_exceptions=True)

    return asyncio.run(go())


def test_sixth_attempt_is_refused_for_15_minutes(redis_url) -> None:
    for _ in range(5):
        asyncio.run(rate_limit.count_attempt(PORTAL_ID))
    with pytest.raises(TooManyAttempts) as error:
        asyncio.run(rate_limit.count_attempt(PORTAL_ID))
    assert 890 < error.value.retry_after <= 900


def test_parallel_attempts_cannot_pass_the_limit(redis_url) -> None:
    results = attempts(PORTAL_ID, 20)
    assert results.count(None) == 5
    assert sum(isinstance(result, TooManyAttempts) for result in results) == 15


def test_the_lock_starts_at_the_fifth_attempt(redis_url) -> None:
    attempts(PORTAL_ID, 4)
    with Redis.from_url(redis_url) as redis:
        (key,) = redis.keys("*")
        redis.expire(key, 10)
        attempts(PORTAL_ID, 1)
        assert redis.ttl(key) > 890


def test_refused_attempts_do_not_make_the_lock_longer(redis_url) -> None:
    attempts(PORTAL_ID, 5)
    with Redis.from_url(redis_url) as redis:
        (key,) = redis.keys("*")
        redis.expire(key, 10)
        attempts(PORTAL_ID, 1)
        assert redis.ttl(key) <= 10


def test_reset_clears_the_count(redis_url) -> None:
    attempts(PORTAL_ID, 5)
    asyncio.run(rate_limit.reset(PORTAL_ID))
    assert attempts(PORTAL_ID, 1) == [None]


def test_other_portal_ids_are_not_locked(redis_url) -> None:
    attempts(PORTAL_ID, 6)
    assert attempts("OGR-1002", 1) == [None]


def test_redis_does_not_have_the_portal_id(redis_url) -> None:
    attempts(PORTAL_ID, 1)
    with Redis.from_url(redis_url, decode_responses=True) as redis:
        assert all(PORTAL_ID.casefold() not in key.casefold() for key in redis.keys("*"))


def test_ip_address_has_20_attempts_in_a_minute(redis_url) -> None:
    for _ in range(20):
        asyncio.run(rate_limit.check_ip("192.0.2.1"))
    with pytest.raises(TooManyAttempts) as error:
        asyncio.run(rate_limit.check_ip("192.0.2.1"))
    assert 0 < error.value.retry_after <= 60
    asyncio.run(rate_limit.check_ip("192.0.2.2"))


def test_login_continues_without_redis(monkeypatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    assert attempts(PORTAL_ID, 6) == [None] * 6
    asyncio.run(rate_limit.check_ip("192.0.2.1"))
    asyncio.run(rate_limit.reset(PORTAL_ID))


@pytest.mark.parametrize(
    ("proxies", "lines", "expected"),
    [
        (None, ["6.6.6.6"], "10.0.0.1"),
        ("1", ["6.6.6.6, 1.2.3.4"], "1.2.3.4"),
        ("1", ["6.6.6.6", "1.2.3.4"], "1.2.3.4"),
        ("2", ["6.6.6.6, 1.2.3.4, 10.0.0.9"], "1.2.3.4"),
        ("2", ["1.2.3.4"], "10.0.0.1"),
        ("1", [], "10.0.0.1"),
    ],
)
def test_client_ip_uses_only_trusted_entries(monkeypatch, proxies, lines, expected) -> None:
    monkeypatch.delenv("TRUSTED_PROXY_COUNT", raising=False)
    if proxies:
        monkeypatch.setenv("TRUSTED_PROXY_COUNT", proxies)
    headers = Headers(raw=[(b"x-forwarded-for", line.encode()) for line in lines])
    request = SimpleNamespace(headers=headers, client=SimpleNamespace(host="10.0.0.1"))
    assert rate_limit.client_ip(request) == expected
