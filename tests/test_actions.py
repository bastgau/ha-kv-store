"""Tests for the actions of the KV Store integration."""

from typing import Any

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from . import async_delete, async_get, async_set


@pytest.mark.usefixtures("init_integration")
async def test_set_get_delete(hass: HomeAssistant) -> None:
    """The three actions read and write keys, and answer with the documented response shapes."""
    await async_set(hass, "ns", "a", 1)
    await async_set(hass, "ns", "b", {"count": 3, "tags": ["x"]})

    assert await async_get(hass, "ns", "a") == {"value": 1}
    assert await async_get(hass, "ns") == {"entries": {"a": 1, "b": {"count": 3, "tags": ["x"]}}}
    assert await async_get(hass, "ns", "absent") == {"value": None}
    assert await async_get(hass, "unknown", "a") == {"value": None}
    assert await async_get(hass, "unknown") == {"entries": {}}

    # The responses are copies: changing them leaves the store as it was.
    one_key = await async_get(hass, "ns", "b")
    whole_namespace = await async_get(hass, "ns")
    one_key["value"]["count"] = 99
    whole_namespace["entries"]["b"]["tags"].append("y")
    assert await async_get(hass, "ns", "b") == {"value": {"count": 3, "tags": ["x"]}}

    await async_delete(hass, "ns", "a")
    assert await async_get(hass, "ns") == {"entries": {"b": {"count": 3, "tags": ["x"]}}}

    await async_delete(hass, "ns")
    assert await async_get(hass, "ns") == {"entries": {}}


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize("value", [b"x", 2**70, {1j}], ids=["bytes", "integer_beyond_64_bits", "set_of_complex"])
async def test_set_rejects_value_not_json(hass: HomeAssistant, value: Any) -> None:
    """A value that JSON cannot hold is refused and leaves the namespace as it was."""
    await async_set(hass, "ns", "key", "kept")

    with pytest.raises(ServiceValidationError) as err:
        await async_set(hass, "ns", "key", value)

    assert err.value.translation_domain == "kv_store"
    assert err.value.translation_key == "value_not_json"
    assert err.value.translation_placeholders == {"namespace": "ns", "key": "key"}
    assert await async_get(hass, "ns") == {"entries": {"key": "kept"}}
