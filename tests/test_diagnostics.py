"""Offline regression tests for local firmware entities using minimal HA stubs."""
import importlib
from enum import IntFlag
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


class Feature(IntFlag):
    INSTALL = 1
    PROGRESS = 4


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


class UpdateEntity:
    @property
    def has_update(self):
        if self.installed_version is None or self.latest_version is None:
            return False
        return self.version_is_newer(self.latest_version, self.installed_version)

    @property
    def state(self):
        # HA 2026.12.3 returns unknown when either version is missing.
        if self.installed_version is None or self.latest_version is None:
            return None
        if self.latest_version == self.installed_version:
            return "off"
        return "on" if self.has_update else "off"


class SensorEntity:
    pass


def mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    return m


package = mod("fp2diag", __path__=[str(Path(__file__).resolve().parents[1] /
                                     "custom_components" / "aqara_fp2_firmware")])
sys.modules["fp2diag"] = package
stubs = {
    "homeassistant": mod("homeassistant"),
    "homeassistant.components": mod("homeassistant.components"),
    "homeassistant.components.update": mod("homeassistant.components.update", UpdateEntity=UpdateEntity,
        UpdateEntityFeature=Feature, UpdateDeviceClass=types.SimpleNamespace(FIRMWARE="firmware")),
    "homeassistant.components.sensor": mod("homeassistant.components.sensor", SensorEntity=SensorEntity,
        SensorDeviceClass=types.SimpleNamespace(ENUM="enum")),
    "homeassistant.const": mod("homeassistant.const", EntityCategory=types.SimpleNamespace(DIAGNOSTIC="diagnostic")),
    "homeassistant.helpers": mod("homeassistant.helpers"),
    "homeassistant.helpers.device_registry": mod("homeassistant.helpers.device_registry"),
    "homeassistant.helpers.entity": mod("homeassistant.helpers.entity", DeviceInfo=dict),
    "homeassistant.helpers.update_coordinator": mod("homeassistant.helpers.update_coordinator",
                                                   CoordinatorEntity=CoordinatorEntity),
}
with patch.dict(sys.modules, stubs):
    update = importlib.import_module("fp2diag.update")
    sensor = importlib.import_module("fp2diag.sensor")
ota = importlib.import_module("fp2diag.local_ota")


def coordinator(version="1.3.6", archive="1.3.6_0003", enabled=True, error=False):
    return types.SimpleNamespace(
        data=types.SimpleNamespace(
            device=ota.Device("PS-S02E", "1.0.0", version, -1),
            release=ota.Release(archive, "a"*32, 123, None) if archive else None,
            catalogue_error=error,
        ),
        entry=types.SimpleNamespace(options={"archive_check": enabled}, data={}),
        device_info=lambda: {"identifiers": {("homekit_controller", "test")}},
        attempt_state="not_requested",
    )


class DiagnosisTests(unittest.IsolatedAsyncioTestCase):
    def entities(self, c):
        return (update.LocalFirmwareUpdate(c, "test"),
                sensor.InstalledMainFirmware(c, "test", {}),
                sensor.ArchivedMainFirmware(c, "test", {}),
                sensor.FirmwareArchiveStatus(c, "test", {}))

    def test_equal_main_versions(self):
        u, installed, archived, status = self.entities(coordinator())
        self.assertEqual(installed.native_value, "1.3.6")
        self.assertEqual(archived.native_value, "1.3.6_0003")
        self.assertEqual(u.latest_version, "1.3.6_0003")
        self.assertEqual(u.state, "off")
        self.assertEqual(status.native_value, "same_main_base")
        self.assertNotIn(Feature.INSTALL, u._attr_supported_features)
        self.assertIsInstance(u._attr_supported_features, Feature)

    def test_newer_main_version(self):
        u, _, _, status = self.entities(coordinator(archive="1.3.7_0001"))
        self.assertEqual(u.state, "on")
        self.assertEqual(status.native_value, "newer_main_available")

    def test_older_archive(self):
        u, _, _, status = self.entities(coordinator(version="1.3.7"))
        self.assertEqual(u.state, "off")
        self.assertEqual(status.native_value, "archive_older")

    def test_missing_archive(self):
        u, installed, archived, status = self.entities(coordinator(archive=None, error=True))
        self.assertIsNone(u.state)
        self.assertEqual(installed.native_value, "1.3.6")
        self.assertIsNone(archived.native_value)
        self.assertEqual(status.native_value, "archive_unavailable")

    def test_disabled_archive_even_if_cached(self):
        u, installed, archived, status = self.entities(coordinator(enabled=False))
        self.assertIsNone(u.state)
        self.assertEqual(installed.native_value, "1.3.6")
        self.assertIsNone(archived.native_value)
        self.assertEqual(status.native_value, "archive_disabled")

    def test_full_build_is_not_newer_main(self):
        u, _, _, status = self.entities(coordinator(version="1.3.6_0003.0100"))
        self.assertEqual(u.state, "off")
        self.assertEqual(status.native_value, "same_main_base")

    async def test_sensor_registration(self):
        c = coordinator()
        entry = types.SimpleNamespace(data={"mode": "local"}, runtime_data=c, unique_id="test")
        added = []
        await sensor.async_setup_entry(None, entry, added.extend)
        self.assertEqual(len(added), 3)
        self.assertEqual(len({s._attr_unique_id for s in added}), 3)
        entry.data = {"mode": "cloud"}
        added.clear()
        await sensor.async_setup_entry(None, entry, added.extend)
        self.assertEqual(added, [])


if __name__ == "__main__":
    unittest.main()
