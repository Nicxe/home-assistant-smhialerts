"""Concurrency, shared throttling and response boundaries."""

import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest

from custom_components.smhi_alerts.http_utils import (
    async_read_json,
    retry_after_seconds,
)
from custom_components.smhi_alerts.snow import SmhiSnowClient
from custom_components.smhi_alerts.snow_depth import _async_json

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
GOOD = {
    "createdTime": NOW.isoformat(),
    "timeSeries": [{"time": (NOW + timedelta(hours=1)).isoformat()}],
}


def client(session):
    return SmhiSnowClient(session, 58, 12, parameters=("wind",))


def session_with(status, delay=None):
    session = MagicMock()
    session.get.return_value.__aenter__.return_value = SimpleNamespace(
        status=status,
        headers={"Retry-After": delay} if delay else {},
        json=AsyncMock(return_value=GOOD),
    )
    return session


@pytest.mark.parametrize("failure", [503, TimeoutError, None])
async def test_four_consumers_share_one_attempt_and_retry(failure):
    session = session_with(503 if failure == 503 else 200)
    if failure is TimeoutError:
        session.get.return_value.__aenter__.side_effect = TimeoutError
    snow = client(session)
    results = await asyncio.gather(
        *(snow.async_get_payload(NOW) for _ in range(4)), return_exceptions=True
    )
    assert session.get.call_count == 1
    assert all(isinstance(x, UpdateFailed) if failure else x == GOOD for x in results)
    session.get.return_value.__aenter__.side_effect = None
    session.get.return_value.__aenter__.return_value.status = 200
    assert await snow.async_get_payload(NOW) == GOOD
    assert session.get.call_count == 2


@pytest.mark.parametrize("cancel_all", [True, False])
async def test_shared_cancel(cancel_all):
    starting, release, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def delayed(*_args):
        starting.set()
        try:
            await release.wait()
            return GOOD
        finally:
            stopped.set()

    snow = client(MagicMock())
    snow._async_get_json = delayed
    first, second = [asyncio.create_task(snow.async_get_payload(NOW)) for _ in range(2)]
    await starting.wait()
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    assert not stopped.is_set()
    if cancel_all:
        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second
    else:
        release.set()
        assert await second == GOOD
    assert stopped.is_set()
    assert snow._inflight is None


@pytest.mark.parametrize("status", [429, 503])
async def test_shared_limits_by_session_service_and_deadline(status):
    session = session_with(status, "120")
    for now in [NOW, NOW + timedelta(seconds=119)]:
        with pytest.raises(UpdateFailed) as err:
            await client(session).async_get_payload(now)
        assert err.value.retry_after == 120 - (now - NOW).total_seconds()
    assert session.get.call_count == 1
    session.get.return_value.__aenter__.return_value.status = 200
    assert await _async_json(session, "stations") == GOOD
    assert await client(session).async_get_payload(NOW + timedelta(seconds=120)) == GOOD
    assert session.get.call_count == 3


async def test_station_catalogue_and_data_share_429():
    session = session_with(429, "3600")
    for endpoint in ["station-list", "station-data"]:
        with pytest.raises(UpdateFailed, match="rate limit"):
            await _async_json(session, endpoint)
    assert session.get.call_count == 1


@pytest.mark.parametrize(
    "value", [None, "inf", "NaN", "0", "-1", "invalid", format_datetime(NOW)]
)
def test_bad_delays(value):
    assert retry_after_seconds(value, NOW, 300) == 300


def test_delay_limits_numeric_and_date():
    for value in ["999999999", format_datetime(NOW + timedelta(days=2))]:
        assert retry_after_seconds(value, NOW, 300) == 86400


async def test_bounded_stream():
    async def chunks(size):
        yield b'["'
        yield b'abc"]'

    response = SimpleNamespace(
        content_type="application/json", content=SimpleNamespace(iter_chunked=chunks)
    )
    assert await async_read_json(response, max_bytes=7) == ["abc"]
    with pytest.raises(ValueError, match="size limit"):
        await async_read_json(response, max_bytes=6)
    response.content_type = "text/html"
    with pytest.raises(ValueError):
        await async_read_json(response)
