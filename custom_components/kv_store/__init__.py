"""The KV Store integration: a persistent key/value store read and written through actions."""

from typing import Final

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import KvStoreConfigEntry, KvStoreCoordinator
from .services import async_setup_services
from .store import KvStore

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]  # pylint: disable=invalid-name
PLATFORMS: Final = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:  # noqa: ARG001
    """Register the actions, whether or not the config entry is loaded.

    Args:
        hass (HomeAssistant): The Home Assistant instance.
        config (ConfigType): The YAML configuration (unused).

    Returns:
        bool: Always True.

    """
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None:
    """Load the store, purge the keys that expired meanwhile, start the periodic purge and add the sensor.

    Args:
        hass (HomeAssistant): The Home Assistant instance.
        entry (KvStoreConfigEntry): The config entry.

    """
    kv_store = KvStore(hass)
    await kv_store.async_load()
    coordinator = KvStoreCoordinator(hass, entry, kv_store)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    # The periodic refresh only runs while the coordinator has a listener, and the sensor is disabled by default.
    entry.async_on_unload(coordinator.async_add_listener(lambda: None))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None:
    """Remove the sensor, stop the periodic purge, then write the store now, so that a reload reads every change back.

    Args:
        hass (HomeAssistant): The Home Assistant instance.
        entry (KvStoreConfigEntry): The config entry.

    """
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    await entry.runtime_data.async_shutdown()
    await entry.runtime_data.kv_store.async_flush()


async def async_remove_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None:  # noqa: ARG001
    """Delete the storage file when the config entry is removed.

    Args:
        hass (HomeAssistant): The Home Assistant instance.
        entry (KvStoreConfigEntry): The config entry (unused).

    """
    await KvStore(hass).async_remove()
