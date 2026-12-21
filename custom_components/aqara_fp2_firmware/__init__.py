"""Aqara FP2 Firmware integration."""
from homeassistant.const import Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AqaraClient
from .coordinator import FP2Coordinator

PLATFORMS = [Platform.UPDATE]


async def async_setup_entry(hass, entry):
    """Set up one authorized device."""
    def save_tokens(tokens):
        hass.config_entries.async_update_entry(entry, data={**entry.data, **tokens})

    client = AqaraClient(async_get_clientsession(hass), entry.data, save_tokens)
    coordinator = FP2Coordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
