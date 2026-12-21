"""Config flow with account verification code (no Aqara password needed)."""
from __future__ import annotations

import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AqaraClient, AqaraError, DeviceError
from .const import DOMAIN, REGIONS

PASSWORD = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))


class FP2FirmwareFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self.client = None
        self.settings = {}

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            self.settings = {key: value.strip() for key, value in user_input.items()}
            self.settings["did"] = self.settings["did"].lower()
            if not re.fullmatch(r"lumi1\.[0-9a-f]{12}", self.settings["did"]):
                errors["did"] = "invalid_did"
            elif not all(self.settings.values()):
                errors["base"] = "invalid_config"
            else:
                await self.async_set_unique_id(self.settings["did"])
                self._abort_if_unique_id_configured()
                self.client = AqaraClient(async_get_clientsession(self.hass), self.settings)
                try:
                    await self.client.send_code()
                except AqaraError:
                    errors["base"] = "cannot_connect"
                else:
                    return await self.async_step_code()
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=vol.Schema({
                vol.Required("region", default="EU"): vol.In(list(REGIONS)),
                vol.Required("account"): str,
                vol.Required("app_id"): str,
                vol.Required("key_id"): str,
                vol.Required("app_key"): PASSWORD,
                vol.Required("did"): str,
            }),
        )

    async def async_step_code(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                await self.client.authorize(user_input["code"].strip())
                device = await self.client.device()
                await self.client.snapshot()
            except DeviceError:
                return self.async_abort(reason="wrong_device")
            except AqaraError:
                errors["base"] = "verification_failed"
            else:
                return self.async_create_entry(
                    title=f"Aqara FP2 – {device.get('deviceName') or 'Firmware'}",
                    data=self.client.data,
                )
        return self.async_show_form(step_id="code", errors=errors, data_schema=vol.Schema({
            vol.Required("code"): PASSWORD,
        }))
