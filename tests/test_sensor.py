"""Tests for the diagnostic key count sensor of the KV Store integration."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from . import async_delete, async_set

ENTITY_ID = "sensor.kv_store_keys"


async def test_sensor(hass: HomeAssistant, freezer: FrozenDateTimeFactory, init_integration: MockConfigEntry) -> None:
    """The sensor is a disabled diagnostic that counts the live keys and lists their expiry times."""
    entity_registry = er.async_get(hass)
    entry = entity_registry.async_get(ENTITY_ID)
    assert entry is not None
    assert entry.unique_id == f"{init_integration.entry_id}_key_count"
    assert entry.entity_category is EntityCategory.DIAGNOSTIC
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert entry.device_id is not None
    device = dr.async_get(hass).async_get(entry.device_id)
    assert device is not None
    assert device.entry_type is dr.DeviceEntryType.SERVICE

    entity_registry.async_update_entity(ENTITY_ID, disabled_by=None)
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "0"
    assert state.attributes["namespaces"] == {}
    assert "namespaces" in state.state_info["unrecorded_attributes"]  # pyright: ignore[reportTypedDictNotRequiredAccess]
    assert state.attributes["state_class"] == SensorStateClass.MEASUREMENT

    # A whole second after the frozen now: the clock must not go back, or the coordinator refresh never fires.
    now = dt_util.utcnow().replace(microsecond=0) + timedelta(seconds=1)
    freezer.move_to(now)
    await async_set(hass, "docker", "grafana", 1, ttl=3600)
    await async_set(hass, "settings", "retries", 3)
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "2"
    assert state.attributes["namespaces"] == {
        "docker": {"grafana": (now + timedelta(hours=1)).isoformat()},
        "settings": {"retries": None},
    }

    await async_delete(hass, "settings", "retries")
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "1"

    freezer.tick(timedelta(hours=1, minutes=5))  # the key expires, then the next refresh tells the sensor
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "0"
