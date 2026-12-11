"""The coordinator of the KV Store integration: the periodic purge of expired keys."""

import logging
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN, UPDATE_INTERVAL
from .store import KvStore

type KvStoreConfigEntry = ConfigEntry[KvStoreCoordinator]

_LOGGER = logging.getLogger(__name__)


class KvStoreCoordinator(DataUpdateCoordinator[None]):
    """Purge expired keys every 5 minutes and tell the sensor to write its state.

    It holds no data: the sensor reads the store itself whenever its listeners are called.

    Attributes:
        config_entry (KvStoreConfigEntry): The config entry.
        kv_store (KvStore): The store of the config entry.

    """

    config_entry: KvStoreConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: KvStoreConfigEntry, kv_store: KvStore) -> None:
        """Create the coordinator.

        Args:
            hass (HomeAssistant): The Home Assistant instance.
            config_entry (KvStoreConfigEntry): The config entry.
            kv_store (KvStore): The store of the config entry, already loaded.

        """
        super().__init__(hass, _LOGGER, config_entry=config_entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self.kv_store = kv_store

    @override
    async def _async_update_data(self) -> None:
        """Purge the expired keys."""
        self.kv_store.purge_expired()
