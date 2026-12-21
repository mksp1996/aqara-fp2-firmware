"""Offline local OTA tests; no actual hardware writes."""
import hashlib
import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

module = types.ModuleType("fp2local")
module.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "aqara_fp2_firmware")]
sys.modules["fp2local"] = module
ota = importlib.import_module("fp2local.local_ota")

VALUES = {"manufacturer": "Aqara", "product": "PS-S02E", "hardware": "1.0.0",
          "status": -1, "firmware": "1.3.6", "model": "lumi.motion.agl001"}
FIRMWARE = b"synthetic test data only"
MD5 = hashlib.md5(FIRMWARE, usedforsecurity=False).hexdigest()
RELEASE = ota.Release("1.3.7_0001", MD5, len(FIRMWARE), None)
DEVICE = ota.Device("PS-S02E", "1.0.0", "1.3.6", -1)
BASE = "http://192.168.1.10:8123"
CDN = "https://cdn.aqara.com/cdn/opencloud-product/test.bin"


def accessory():
    info, service = [], []
    for iid, (name, uuid) in enumerate(ota.UUIDS.items(), 1):
        char = {"iid": iid, "type": uuid, "perms": ["pr"] if name in ota.READ else ["pw"],
                "format": "int" if name == "status" else "string",
                "maxLen": 64, "value": VALUES.get(name)}
        (info if name in {"manufacturer", "product", "hardware"} else service).append(char)
    return [{"aid": 1, "services": [{"type": ota.INFO, "characteristics": info},
                                  {"type": ota.OTA, "characteristics": service}]}]


class LocalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.map, = ota.discover(accessory())

    def test_exact_discovery(self):
        self.assertEqual(self.map.url_limit, 64)
        self.assertEqual(set(self.map.iids), set(ota.UUIDS))

    def test_discovery_wrong_model(self):
        a = accessory()
        a[0]["services"][0]["characteristics"][1]["value"] = "another product"
        self.assertEqual(ota.discover(a), [])

    def test_discovery_wrong_permission(self):
        a = accessory()
        for c in a[0]["services"][1]["characteristics"]:
            if c["type"] == ota.UUIDS["url"]:
                c["perms"] = ["pr"]
        self.assertEqual(ota.discover(a), [])

    def test_duplicate_accessory(self):
        with self.assertRaises(ota.OtaError):
            ota.discover(accessory() + accessory())

    async def test_live_read(self):
        pairing = types.SimpleNamespace(get_characteristics=AsyncMock(return_value={
            (1, self.map.iids[name]): {"value": value} for name, value in VALUES.items()
        }))
        self.assertEqual(await ota.read_device(pairing, self.map), DEVICE)
        pairing.get_characteristics.assert_awaited_once()
        pairing.get_characteristics.return_value[(1, self.map.iids["model"])] = {"value": "wrong"}
        with self.assertRaises(ota.OtaError):
            await ota.read_device(pairing, self.map)

    async def test_live_read_failure(self):
        pairing = types.SimpleNamespace(get_characteristics=AsyncMock(return_value={}))
        with self.assertRaises(ota.OtaError):
            await ota.read_device(pairing, self.map)

    def test_catalogue(self):
        readme = "- Latest: au: [1.3.6_0003](lumi.motion.agl001/1.3.6_0003/), eu: [1.3.7_0001](lumi.motion.agl001/1.3.7_0001/)"
        self.assertEqual(ota.catalogue_version(readme, "eu"), RELEASE.version)
        with self.assertRaises(ota.OtaError):
            ota.catalogue_version(readme, "cn")

    def test_metadata(self):
        info = {"model": ota.MODEL, "firmwareVersion": RELEASE.version, "regions": ["eu"],
                "firmwareMD5": MD5.upper(), "fileSize": len(FIRMWARE)}
        self.assertEqual(ota.validate_release(info, RELEASE.version, "eu"), RELEASE)
        for changes in ({"model": "wrong"}, {"regions": ["us"]}, {"fileSize": 0},
                        {"firmwareVersion": "1.3.8_0001"}, {"firmwareMD5": "invalid"}):
            with self.subTest(changes=changes), self.assertRaises(ota.OtaError):
                ota.validate_release({**info, **changes}, RELEASE.version, "eu")

    def test_source_url(self):
        self.assertEqual(ota.source_url(CDN), CDN)
        for url in (CDN.replace("https", "http"), CDN + "?secret=1", CDN + "#fragment",
                    CDN.replace("cdn.aqara.com", "cdn.aqara.com.evil.example"), CDN.replace("test.bin", "../test.bin"),
                    CDN.replace("test.bin", "%2e%2e/test.bin"), "https://user@cdn.aqara.com/cdn/opencloud-product/test"):
            with self.subTest(url=url), self.assertRaises(ota.OtaError):
                ota.source_url(url)

    def test_lan_url(self):
        self.assertEqual(ota.lan_url(BASE + "/"), BASE)
        for url in ("http://127.0.0.1:8123", "http://8.8.8.8", "http://192.168.1.10/abc",
                    "http://localhost", "http://user@192.168.1.10", BASE + "?token=1"):
            with self.subTest(url=url), self.assertRaises(ota.OtaError):
                ota.lan_url(url)

    def test_safe_preflight(self):
        ota.validate_install(DEVICE, RELEASE, RELEASE.version, True, ota.CONFIRMATION, None)
        for device, version, enabled, confirmation, previous in (
            (DEVICE, RELEASE.version, False, ota.CONFIRMATION, None),
            (DEVICE, RELEASE.version, True, "yes", None),
            (DEVICE, "1.3.7_0001.0100", True, ota.CONFIRMATION, None),
            (ota.Device("PS-S02D", "1.0.0", "1.3.6", -1), RELEASE.version, True, ota.CONFIRMATION, None),
            (ota.Device("PS-S02E", "2.0.0", "1.3.6", -1), RELEASE.version, True, ota.CONFIRMATION, None),
            (ota.Device("PS-S02E", "1.0.0", "1.3.6", 0), RELEASE.version, True, ota.CONFIRMATION, None),
            (ota.Device("PS-S02E", "1.0.0", "1.3.7_0002.0100", -1), RELEASE.version, True, ota.CONFIRMATION, None),
            (DEVICE, RELEASE.version, True, ota.CONFIRMATION, RELEASE.version),
        ):
            with self.subTest(device=device, version=version), self.assertRaises(ota.OtaError):
                ota.validate_install(device, RELEASE, version, enabled, confirmation, previous)

    def test_image_verification(self):
        ota.verify_image(FIRMWARE, RELEASE)
        for payload in (b"", b"x" * len(FIRMWARE), FIRMWARE+b"x"):
            with self.assertRaises(ota.OtaError):
                ota.verify_image(payload, RELEASE)

    def test_staged_url_and_expiration(self):
        store = ota.StageStore()
        with patch.object(ota.time, "monotonic", return_value=100):
            link = store.stage(FIRMWARE, RELEASE, BASE, 64)
            self.assertLessEqual(len(link), 64)
            token = link.rsplit("/", 1)[1]
            self.assertEqual(store.get(token), FIRMWARE)
            self.assertIsNone(store.get("wrong"))
            with self.assertRaises(ota.OtaError):
                store.stage(FIRMWARE, RELEASE, BASE, 30)
        with patch.object(ota.time, "monotonic", return_value=1900):
            self.assertIsNone(store.get(token))

    async def test_one_real_write_call(self):
        pairing = types.SimpleNamespace(put_characteristics=AsyncMock(return_value={}))
        url = ota.StageStore().stage(FIRMWARE, RELEASE, BASE, self.map.url_limit)
        await ota.write_ota(pairing, self.map, url, RELEASE)
        pairing.put_characteristics.assert_awaited_once_with([
            (1, self.map.iids["checksum"], MD5), (1, self.map.iids["url"], url)])

    async def test_failed_write_no_retry(self):
        pairing = types.SimpleNamespace(put_characteristics=AsyncMock(return_value={
            (1, self.map.iids["url"]): {"status": -70402}}))
        with self.assertRaises(ota.OtaError):
            await ota.write_ota(pairing, self.map, BASE, RELEASE)
        self.assertEqual(pairing.put_characteristics.await_count, 1)


if __name__ == "__main__":
    unittest.main()
