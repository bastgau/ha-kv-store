"""Tests for the config flow of the KV Store integration."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType


async def test_config_flow_single_instance(hass: HomeAssistant) -> None:
    """The user step asks for a confirmation and creates the entry; a second flow aborts."""
    result = await hass.config_entries.flow.async_init("kv_store", context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "KV Store"
    assert result["data"] == {}

    result = await hass.config_entries.flow.async_init("kv_store", context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"
