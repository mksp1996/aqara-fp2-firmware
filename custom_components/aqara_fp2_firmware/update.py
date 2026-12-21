"""Home Assistant firmware update entity."""
from homeassistant.components.update import UpdateDeviceClass, UpdateEntity, UpdateEntityFeature
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MODELS


async def async_setup_entry(hass, entry, async_add_entities):
    did = entry.data["did"]
    serial = did.split(".")[-1].lower()
    registry = dr.async_get(hass)
    # Only link the existing HomeKit device when the exact serial and model match.
    matches = [
        device for device in registry.devices.values()
        if device.model in MODELS and device.manufacturer
        and device.manufacturer.lower() == "aqara"
        and (device.serial_number or "").lower().replace(":", "").replace("-", "") == serial
        and device.identifiers
    ]
    if len(matches) == 1:
        info = DeviceInfo(identifiers=set(matches[0].identifiers))
    else:
        info = DeviceInfo(
            identifiers={(DOMAIN, did)}, manufacturer="Aqara", model="FP2 (PS-S02E/PS-S02D)",
            name=entry.title,
        )
    async_add_entities([FP2FirmwareUpdate(entry.runtime_data, did, info)])


class FP2FirmwareUpdate(CoordinatorEntity, UpdateEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "firmware"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_supported_features = UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS

    def __init__(self, coordinator, did, device_info):
        super().__init__(coordinator)
        self._attr_unique_id = f"{did}_firmware"
        self._attr_device_info = device_info

    @property
    def installed_version(self):
        return self.coordinator.data.installed

    @property
    def latest_version(self):
        return self.coordinator.data.latest

    @property
    def in_progress(self):
        return self.coordinator.busy

    @property
    def update_percentage(self):
        data = self.coordinator.data
        return data.progress if data.status in (1, 4) else None

    @property
    def release_summary(self):
        return self.coordinator.data.notes

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        return {
            "cloud_online": data.online,
            "ota_status": {0: "success", 1: "upgrading", 2: "failed", 3: "unknown", 4: "waiting"}[data.status],
            "catalogue_scope": "published model releases; actual eligibility decided by Aqara",
        }

    async def async_install(self, version, backup, **kwargs):
        await self.coordinator.install_latest(version, backup)
