"""Warnings must be usable while an independent optional source is pending."""

import asyncio
import json
from unittest.mock import patch

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.smhi_alerts.const import DOMAIN

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")
COORDS = {
    "mode": "coordinate",
    "latitude": 58.1234,
    "longitude": 15.1234,
    "radius_km": 10,
    "language": "sv",
}
AUTO = "SMHI Alert (58.1234,15.1234 @ 10km)"
DATA = {
    "alerts_count": 1,
    "warnings_count": 1,
    "messages_count": 0,
    "data_quality": "complete",
    "highest_severity": "RED",
    "messages": [{"text": "private detail"}],
}


@pytest.fixture(autouse=True)
def mock_network():
    with (
        patch("custom_components.smhi_alerts.async_setup_frontend"),
        patch(
            "custom_components.smhi_alerts.sensor.SmhiAlertCoordinator._async_update_data",
            return_value={"state": "Varning", "attributes": DATA},
        ) as warnings,
    ):
        yield warnings


@pytest.mark.parametrize("cancel", [True, False])
async def test_warnings_do_not_wait_for_thunder(hass, cancel):
    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def slow():
        started.set()
        try:
            await release.wait()
            return {"current": {"probability": 42}}
        finally:
            finished.set()

    entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        data={
            **COORDS,
            "thunder_probability_enabled": True,
            "thunder_probability_location": {"latitude": 58, "longitude": 15},
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.smhi_alerts.thunder.SmhiThunderCoordinator._async_update_data",
        side_effect=slow,
    ):
        setup = asyncio.create_task(hass.config_entries.async_setup(entry.entry_id))
        try:
            await asyncio.wait_for(started.wait(), timeout=3)
            assert await asyncio.wait_for(asyncio.shield(setup), timeout=1)

            def state(key):
                return hass.states.get(
                    er.async_get(hass).async_get_entity_id(
                        "sensor", DOMAIN, f"{entry.entry_id}_{key}"
                    )
                ).state

            assert state("smhi_alert_sensor") == "Varning"
            assert state("thunder_probability") == "unavailable"
            if not cancel:
                release.set()
                await asyncio.wait_for(finished.wait(), timeout=2)
                assert state("thunder_probability") == "42"
            assert await asyncio.wait_for(
                hass.config_entries.async_unload(entry.entry_id), timeout=2
            )
            assert finished.is_set()
        finally:
            release.set()
            await setup


@pytest.mark.parametrize("original_title", [AUTO, "Custom name"])
async def test_private_defaults_and_diagnostics(hass, original_title, caplog):
    from custom_components.smhi_alerts.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        title=original_title,
        unique_id="coord:58.1234,15.1234:10:sv",
        version=4,
        data=COORDS,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert "58.1234" not in entry.title and "58.1234" not in entry.unique_id
    if original_title != AUTO:
        assert entry.title == original_title
    assert "58.1234" not in caplog.text
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["warnings_count"] == 1
    assert all(
        x not in json.dumps(result)
        for x in [
            "58.1234",
            "15.1234",
            "private detail",
            entry.entry_id,
            entry.title,
            "http",
        ]
    )
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_setup_passes_delayed_retry(hass, mock_network):
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.smhi_alerts import async_setup_entry

    entry = MockConfigEntry(domain=DOMAIN, version=4, data=COORDS)
    entry.add_to_hass(hass)
    entry._async_set_state(hass, ConfigEntryState.SETUP_IN_PROGRESS, None)
    mock_network.side_effect = UpdateFailed("rate limited", retry_after=120)
    with pytest.raises(ConfigEntryNotReady) as err:
        await async_setup_entry(hass, entry)
    assert err.value.retry_after == 120


async def test_shared_point_across_entries_unload_and_distinct_locations(hass):
    """The same service/point has one pending request until the last consumer leaves."""
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    from custom_components.smhi_alerts.snow import SmhiSnowClient

    release = asyncio.Event()
    started = asyncio.Queue()

    async def delayed(self, url, now):
        started.put_nowait(self)
        await release.wait()
        now = dt_util.utcnow()
        return {
            "createdTime": now.isoformat(),
            "timeSeries": [
                {
                    "time": (now + timedelta(minutes=30)).isoformat(),
                    "data": {"thunderstorm_probability": 31},
                }
            ],
        }

    async def create(lon):
        entry = MockConfigEntry(
            domain=DOMAIN,
            version=4,
            data={
                "mode": "district",
                "district": "12",
                "thunder_probability_enabled": True,
                "thunder_probability_location": {"latitude": 58, "longitude": lon},
            },
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        return entry

    with patch.object(SmhiSnowClient, "_async_get_json", delayed):
        first = await create(15)
        client = await asyncio.wait_for(started.get(), 2)
        second = await create(15)
        third = await create(16)
        other = await asyncio.wait_for(started.get(), 2)
        assert other is not client
        assert second.runtime_data.thunder._client is client
        assert third.runtime_data.thunder._client is other
        assert await hass.config_entries.async_unload(first.entry_id)
        assert not client._inflight.done()
        release.set()
        async with asyncio.timeout(2):
            while (
                not second.runtime_data.thunder.last_update_success
                or not third.runtime_data.thunder.last_update_success
            ):
                await asyncio.sleep(0.01)
        assert second.runtime_data.thunder.data["current"]["probability"] == 31
        assert started.empty()
        for entry in (second, third):
            assert await hass.config_entries.async_unload(entry.entry_id)
