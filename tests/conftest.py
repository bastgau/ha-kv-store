"""Shared fixtures for the KV Store tests."""

from pathlib import Path
from typing import Any

# Imported before any Home Assistant fixture starts, so that Home Assistant finds the
# integration under the repository's custom_components/. pytest-homeassistant enables
# custom integrations by default: no fixture is needed for that.
import custom_components  # noqa: F401  # pylint: disable=unused-import
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.util.json import load_json_object

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def storage_v1() -> dict[str, Any]:
    """Return the version 1 storage envelope, as in .storage/kv_store (a new copy for each test)."""
    return dict(load_json_object(FIXTURES / "storage_v1.json"))


@pytest.fixture
def mock_config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Add a KV Store config entry to Home Assistant, without setting it up."""
    entry = MockConfigEntry(domain="kv_store", title="KV Store", data={})
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def init_integration(hass: HomeAssistant, mock_config_entry: MockConfigEntry) -> MockConfigEntry:  # pylint: disable=redefined-outer-name
    """Set up the config entry on an empty store."""
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    return mock_config_entry
