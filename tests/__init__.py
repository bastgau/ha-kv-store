"""Tests for the KV Store Home Assistant integration."""

from typing import Any

from homeassistant.core import HomeAssistant, ServiceResponse


async def async_set(hass: HomeAssistant, namespace: str, key: str, value: Any, ttl: int | None = None) -> None:
    """Call kv_store.set."""
    data: dict[str, Any] = {"namespace": namespace, "key": key, "value": value}
    if ttl is not None:
        data["ttl"] = ttl
    await hass.services.async_call("kv_store", "set", data, blocking=True)


async def async_get(hass: HomeAssistant, namespace: str, key: str | None = None) -> ServiceResponse:
    """Call kv_store.get and return its response."""
    data: dict[str, Any] = {"namespace": namespace}
    if key is not None:
        data["key"] = key
    return await hass.services.async_call("kv_store", "get", data, blocking=True, return_response=True)


async def async_delete(hass: HomeAssistant, namespace: str, key: str | None = None) -> None:
    """Call kv_store.delete."""
    data: dict[str, Any] = {"namespace": namespace}
    if key is not None:
        data["key"] = key
    await hass.services.async_call("kv_store", "delete", data, blocking=True)
