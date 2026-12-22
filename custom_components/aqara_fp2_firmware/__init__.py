"""Aqara FP2 Firmware: local mode and backwards-compatible cloud entries."""
import voluptuous as vol
from homeassistant.const import Platform
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_register_admin_service

from .api import AqaraClient
from .const import DOMAIN
from .coordinator import FP2Coordinator
from .local import FirmwareView, LocalCoordinator
from .local_ota import CONFIRMATION, StageStore

PLATFORMS = [Platform.UPDATE, Platform.SENSOR]


async def async_setup(hass, config):
    """Register local image serving and explicitly confirmed admin action."""
    store = StageStore()
    hass.data[DOMAIN] = store
    hass.http.register_view(FirmwareView(store))

    async def install(call):
        entity = er.async_get(hass).async_get(call.data["entity_id"])
        if (entity is None or entity.domain != "update" or entity.platform != DOMAIN
                or not entity.config_entry_id):
            raise HomeAssistantError("Select an Aqara FP2 Firmware update entity")
        entry = hass.config_entries.async_get_entry(entity.config_entry_id)
        if not entry or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED or entry.data.get("mode") != "local":
            raise HomeAssistantError("Select a loaded local FP2 Firmware integration")
        coordinator = entry.runtime_data
        if not isinstance(coordinator, LocalCoordinator):
            raise HomeAssistantError("Local FP2 coordinator not available")
        await coordinator.experimental_install(call.data["version"], call.data["download_url"],
                                               call.data["local_base_url"], call.data["confirmation"])

    async_register_admin_service(hass, DOMAIN, "experimental_install", install, schema=vol.Schema({
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("version"): cv.string,
        vol.Required("download_url"): cv.string,
        vol.Required("local_base_url"): cv.string,
        vol.Required("confirmation"): vol.In([CONFIRMATION]),
    }))
    return True


async def async_setup_entry(hass, entry):
    if entry.data.get("mode") == "local":
        coordinator = LocalCoordinator(hass, entry, hass.data[DOMAIN])
    else:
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
