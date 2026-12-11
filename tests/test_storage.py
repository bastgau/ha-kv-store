"""Tests for what the KV Store integration keeps across reloads, expiry and removal."""

import copy
from datetime import datetime, timedelta, timezone
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from . import async_get, async_set


async def test_data_survives_reload(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    storage_v1: dict[str, Any],
) -> None:
    """Stored keys are served at setup, and a change made just before a reload is read back in the same format."""
    freezer.move_to("2026-12-10T14:10:00+01:00")  # the key with an expiry in the fixture must still be live
    hass_storage["kv_store"] = storage_v1
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert await async_get(hass, "docker_uptime") == {
        "entries": {"grafana": "2026-12-09T08:00:00+01:00", "portainer": "2026-12-10T14:05:00+01:00"}
    }
    assert await async_get(hass, "settings", "retries") == {"value": {"count": 3, "tags": ["a", "b"]}}

    # Reloaded before the delayed write: only the flush on unload can save this key.
    await async_set(hass, "docker_uptime", "loki", datetime(2026, 12, 10, 14, 5, tzinfo=timezone(timedelta(hours=1))))
    assert await async_get(hass, "docker_uptime", "loki") == {"value": "2026-12-10T14:05:00+01:00"}
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert await async_get(hass, "docker_uptime", "loki") == {"value": "2026-12-10T14:05:00+01:00"}
    expected = copy.deepcopy(storage_v1)
    expected["data"]["namespaces"]["docker_uptime"]["loki"] = {"value": "2026-12-10T14:05:00+01:00", "expires_at": None}
    assert hass_storage["kv_store"] == expected


@pytest.mark.usefixtures("init_integration")
async def test_ttl_expiry(hass: HomeAssistant, hass_storage: dict[str, Any], freezer: FrozenDateTimeFactory) -> None:
    """A key with a ttl is served until it expires, then hidden, then dropped from the file with its empty namespace.

    An expired key is also dropped by the 5-minute refresh alone, while the sensor is disabled.
    """
    with pytest.raises(probatio.Invalid):  # a ttl of 0 must not create a permanent key
        await async_set(hass, "ns", "zero", "never stored", ttl=0)
    await async_set(hass, "ns", "short", "temporary", ttl=60)
    await async_set(hass, "ns", "long", "permanent")
    await async_set(hass, "temp", "key", "temporary", ttl=60)

    freezer.tick(timedelta(seconds=59))
    assert await async_get(hass, "ns", "short") == {"value": "temporary"}

    freezer.tick(timedelta(seconds=1))
    assert await async_get(hass, "ns", "short") == {"value": None}
    assert await async_get(hass, "ns") == {"entries": {"long": "permanent"}}

    await async_set(hass, "other", "key", 1)
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass_storage["kv_store"]["data"]["namespaces"] == {
        "ns": {"long": {"value": "permanent", "expires_at": None}},
        "other": {"key": {"value": 1, "expires_at": None}},
    }

    # No action call from here on: only the coordinator refresh can purge.
    await async_set(hass, "late", "key", "temporary", ttl=60)
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert "late" in hass_storage["kv_store"]["data"]["namespaces"]

    freezer.tick(timedelta(minutes=5))
    async_fire_time_changed(hass)  # the refresh purges the expired key and schedules the save
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert "late" not in hass_storage["kv_store"]["data"]["namespaces"]


async def test_actions_after_unload_and_remove(
    hass: HomeAssistant, hass_storage: dict[str, Any], init_integration: MockConfigEntry
) -> None:
    """An unloaded entry refuses the actions but keeps its file; removing the entry deletes the file."""
    await hass.config_entries.async_unload(init_integration.entry_id)
    assert init_integration.state is ConfigEntryState.NOT_LOADED

    with pytest.raises(ServiceValidationError) as err:
        await async_get(hass, "ns")
    assert err.value.translation_key == "service_config_entry_not_loaded"
    with pytest.raises(ServiceValidationError) as err:
        await async_set(hass, "ns", "key", 1)
    assert err.value.translation_key == "service_config_entry_not_loaded"
    assert "kv_store" in hass_storage

    await hass.config_entries.async_remove(init_integration.entry_id)
    assert "kv_store" not in hass_storage
