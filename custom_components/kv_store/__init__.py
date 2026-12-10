"""The KV Store integration: a persistent key/value store read and written through actions."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .services import async_setup_services
from .store import KvStore, KvStoreConfigEntry

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]  # pylint: disable=invalid-name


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
    """Load the store into the config entry.

    Args:
        hass (HomeAssistant): The Home Assistant instance.
        entry (KvStoreConfigEntry): The config entry.

    """
    kv_store = KvStore(hass)
    await kv_store.async_load()
    entry.runtime_data = kv_store


async def async_unload_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None:  # noqa: ARG001
    """Write the store now, so that a reload reads every change back.

    Args:
        hass (HomeAssistant): The Home Assistant instance (unused).
        entry (KvStoreConfigEntry): The config entry.

    """
    await entry.runtime_data.async_flush()


async def async_remove_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None:  # noqa: ARG001
    """Delete the storage file when the config entry is removed.

    Args:
        hass (HomeAssistant): The Home Assistant instance.
        entry (KvStoreConfigEntry): The config entry (unused).

    """
    await KvStore(hass).async_remove()
