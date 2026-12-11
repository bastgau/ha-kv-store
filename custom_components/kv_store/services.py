"""The actions of the KV Store integration."""

import probatio

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.json import json_bytes
from homeassistant.util.json import json_loads

from .const import (
    ATTR_KEY,
    ATTR_NAMESPACE,
    ATTR_TTL,
    ATTR_VALUE,
    DOMAIN,
    RESPONSE_ENTRIES,
    RESPONSE_VALUE,
    SERVICE_DELETE,
    SERVICE_GET,
    SERVICE_SET,
)
from .coordinator import KvStoreConfigEntry, KvStoreCoordinator

_NON_EMPTY_STRING = probatio.All(cv.string, probatio.Length(min=1))

SET_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_NAMESPACE): _NON_EMPTY_STRING,
        probatio.Required(ATTR_KEY): _NON_EMPTY_STRING,
        probatio.Required(ATTR_VALUE): cv.match_all,
        probatio.Optional(ATTR_TTL): probatio.All(probatio.Coerce(int), probatio.Range(min=1)),
    }
)
GET_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_NAMESPACE): _NON_EMPTY_STRING,
        probatio.Optional(ATTR_KEY): _NON_EMPTY_STRING,
    }
)
DELETE_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_NAMESPACE): _NON_EMPTY_STRING,
        probatio.Optional(ATTR_KEY): _NON_EMPTY_STRING,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions of the integration.

    Args:
        hass (HomeAssistant): The Home Assistant instance.

    """
    hass.services.async_register(DOMAIN, SERVICE_SET, _async_set, schema=SET_SCHEMA)  # pyright: ignore[reportUnknownMemberType]
    hass.services.async_register(  # pyright: ignore[reportUnknownMemberType]
        DOMAIN, SERVICE_GET, _async_get, schema=GET_SCHEMA, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(DOMAIN, SERVICE_DELETE, _async_delete, schema=DELETE_SCHEMA)  # pyright: ignore[reportUnknownMemberType]


@callback
def _async_set(call: ServiceCall) -> None:
    """Write one key.

    Args:
        call (ServiceCall): The action call.

    Raises:
        ServiceValidationError: If the value cannot be stored as JSON.

    """
    namespace: str = call.data[ATTR_NAMESPACE]
    key: str = call.data[ATTR_KEY]
    try:
        value = json_loads(json_bytes(call.data[ATTR_VALUE]))
    except TypeError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="value_not_json",
            translation_placeholders={"namespace": namespace, "key": key},
        ) from err
    coordinator = _get_coordinator(call)
    coordinator.kv_store.set_value(namespace, key, value, call.data.get(ATTR_TTL))
    coordinator.async_update_listeners()


@callback
def _async_get(call: ServiceCall) -> ServiceResponse:
    """Read one key, or every key of the namespace when no key is given.

    Args:
        call (ServiceCall): The action call.

    Returns:
        ServiceResponse: The value of the key, or the entries of the namespace.

    """
    kv_store = _get_coordinator(call).kv_store
    namespace: str = call.data[ATTR_NAMESPACE]
    if ATTR_KEY in call.data:
        return {RESPONSE_VALUE: kv_store.get_value(namespace, call.data[ATTR_KEY])}
    return {RESPONSE_ENTRIES: kv_store.get_entries(namespace)}


@callback
def _async_delete(call: ServiceCall) -> None:
    """Delete one key, or the whole namespace when no key is given.

    Args:
        call (ServiceCall): The action call.

    """
    coordinator = _get_coordinator(call)
    namespace: str = call.data[ATTR_NAMESPACE]
    if ATTR_KEY in call.data:
        coordinator.kv_store.delete_key(namespace, call.data[ATTR_KEY])
    else:
        coordinator.kv_store.delete_namespace(namespace)
    coordinator.async_update_listeners()


def _get_coordinator(call: ServiceCall) -> KvStoreCoordinator:
    """Find the coordinator, which holds the store, of the single loaded config entry.

    Args:
        call (ServiceCall): The action call.

    Returns:
        KvStoreCoordinator: The coordinator of the config entry.

    """
    entry: KvStoreConfigEntry = service.async_get_config_entry(call.hass, DOMAIN, None)
    return entry.runtime_data
