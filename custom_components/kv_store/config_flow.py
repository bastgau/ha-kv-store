"""Config flow of the KV Store integration."""

from typing import Any, override

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN, TITLE


class KvStoreConfigFlow(ConfigFlow, domain=DOMAIN):
    """A single confirmation step; single_config_entry in the manifest allows one entry only."""

    VERSION = 1

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for confirmation, then create the entry.

        Args:
            user_input (dict[str, Any] | None): The submitted form, or None when the step starts.

        Returns:
            ConfigFlowResult: The confirmation form, or the created entry.

        """
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title=TITLE, data={})
