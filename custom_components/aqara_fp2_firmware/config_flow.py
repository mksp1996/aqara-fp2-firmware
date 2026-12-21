"""Select an already paired FP2 without Aqara credentials."""
from __future__ import annotations

import asyncio

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback

from .const import DOMAIN
from .local import candidates, selected
from .local_ota import REGION_CODES, read_device


def settings_schema(options):
    return {
        vol.Required("archive_check", default=options.get("archive_check", True)): bool,
        vol.Required("region", default=options.get("region", "eu")): vol.In(list(REGION_CODES)),
        vol.Required("experimental", default=options.get("experimental", False)): bool,
    }


class FP2FirmwareFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        choices = candidates(self.hass)
        if not choices:
            return self.async_abort(reason="no_fp2")
        if user_input is not None:
            key = user_input["device"]
            if key not in choices:
                errors["base"] = "cannot_connect"
            else:
                entry_id, aid = key.rsplit(":", 1)
                await self.async_set_unique_id("homekit:" + key)
                self._abort_if_unique_id_configured()
                try:
                    conn, mapping = selected(self.hass, entry_id, int(aid))
                    async with asyncio.timeout(25):
                        await read_device(conn.pairing, mapping)
                except Exception:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_create_entry(
                        title=choices[key],
                        data={"mode": "local", "homekit_entry_id": entry_id, "aid": int(aid)},
                        options={k: user_input[k] for k in ("archive_check", "region", "experimental")},
                    )
        return self.async_show_form(step_id="user", errors=errors,
            data_schema=vol.Schema({vol.Required("device"): vol.In(choices), **settings_schema({})}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return FP2OptionsFlow()


class FP2OptionsFlow(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if self.config_entry.data.get("mode") != "local":
            return self.async_abort(reason="legacy_cloud")
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=vol.Schema(settings_schema(self.config_entry.options)))
