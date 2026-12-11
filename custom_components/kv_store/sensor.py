"""The diagnostic sensor of the KV Store integration: the number of keys."""

from typing import override

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import ATTR_NAMESPACES, DOMAIN
from .coordinator import KvStoreConfigEntry, KvStoreCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: KvStoreConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensor of the config entry.

    Args:
        hass (HomeAssistant): The Home Assistant instance (unused).
        entry (KvStoreConfigEntry): The config entry.
        async_add_entities (AddConfigEntryEntitiesCallback): Adds the entities of the platform.

    """
    async_add_entities([KvStoreKeyCountSensor(entry.runtime_data)])


class KvStoreKeyCountSensor(CoordinatorEntity[KvStoreCoordinator], SensorEntity):  # pyright: ignore[reportIncompatibleVariableOverride]
    """The number of keys that have not expired, with the expiry time of each key as an unrecorded attribute.

    Attributes:
        _attr_has_entity_name (bool): The name is prefixed with the device name.
        _attr_translation_key (str): The key of the name, attribute name and icon in the translations and icons.
        _attr_entity_category (EntityCategory): Diagnostic.
        _attr_entity_registry_enabled_default (bool): Disabled until the user enables it.
        _attr_state_class (SensorStateClass): Measurement, for long-term statistics of the number of keys.
        _unrecorded_attributes (frozenset[str]): The attributes the recorder leaves out: the keys and expiry times.
        _attr_unique_id (str): The config entry id followed by _key_count.
        _attr_device_info (DeviceInfo): The KV Store service device.

    """

    _attr_has_entity_name = True
    _attr_translation_key = "key_count"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    # A class attribute: Entity.__init_subclass__ reads it once per class.
    _unrecorded_attributes = frozenset({ATTR_NAMESPACES})

    def __init__(self, coordinator: KvStoreCoordinator) -> None:
        """Create the sensor.

        Args:
            coordinator (KvStoreCoordinator): The coordinator of the config entry.

        """
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_key_count"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    @override
    def native_value(self) -> int:  # pyright: ignore[reportIncompatibleVariableOverride]
        """Count the keys that have not expired, across all namespaces.

        Returns:
            int: The number of keys.

        """
        return sum(len(keys) for keys in self.coordinator.kv_store.get_expiries().values())

    @property
    @override
    def extra_state_attributes(self) -> dict[str, dict[str, dict[str, str | None]]]:  # pyright: ignore[reportIncompatibleVariableOverride]
        """List the keys of each namespace with their expiry time.

        Returns:
            dict[str, dict[str, dict[str, str | None]]]: By namespace, the ISO 8601 UTC expiry of each key, or None.

        """
        return {
            ATTR_NAMESPACES: {
                namespace: {
                    key: None if expires_at is None else dt_util.utc_from_timestamp(expires_at).isoformat()
                    for key, expires_at in keys.items()
                }
                for namespace, keys in self.coordinator.kv_store.get_expiries().items()
            }
        }
