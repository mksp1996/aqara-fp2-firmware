"""Read-only diagnostic sensors for local FP2 firmware information."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .local_ota import base_version

CHECK_STATES = (
    "archive_disabled", "archive_unavailable", "newer_main_available",
    "same_main_base", "archive_older",
)


def archive_status(snapshot, archive_enabled):
    """Report what was actually checked; no claim about full build or radar."""
    if not archive_enabled:
        return "archive_disabled"
    if snapshot.catalogue_error or snapshot.release is None:
        return "archive_unavailable"
    installed = base_version(snapshot.device.firmware)
    archived = base_version(snapshot.release.version)
    if archived > installed:
        return "newer_main_available"
    if archived < installed:
        return "archive_older"
    return "same_main_base"


async def async_setup_entry(hass, entry, async_add_entities):
    if entry.data.get("mode") != "local":
        return
    coordinator = entry.runtime_data
    device_info = coordinator.device_info()
    async_add_entities([
        InstalledMainFirmware(coordinator, entry.unique_id, device_info),
        ArchivedMainFirmware(coordinator, entry.unique_id, device_info),
        FirmwareArchiveStatus(coordinator, entry.unique_id, device_info),
    ])


class Fp2DiagnosticSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, unique_id, device_info):
        super().__init__(coordinator)
        self._attr_unique_id = f"{unique_id}_{self._attr_translation_key}"
        self._attr_device_info = device_info


class InstalledMainFirmware(Fp2DiagnosticSensor):
    _attr_translation_key = "installed_main_firmware"
    _attr_icon = "mdi:chip"

    @property
    def native_value(self):
        return self.coordinator.data.device.firmware


class ArchivedMainFirmware(Fp2DiagnosticSensor):
    _attr_translation_key = "archived_main_firmware"
    _attr_icon = "mdi:cloud-download-outline"

    @property
    def native_value(self):
        data = self.coordinator.data
        if not self.coordinator.entry.options.get("archive_check", True) or data.catalogue_error:
            return None
        return data.release.version if data.release else None


class FirmwareArchiveStatus(Fp2DiagnosticSensor):
    _attr_translation_key = "firmware_archive_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(CHECK_STATES)
    _attr_icon = "mdi:information-outline"

    @property
    def native_value(self):
        return archive_status(self.coordinator.data, self.coordinator.entry.options.get("archive_check", True))
