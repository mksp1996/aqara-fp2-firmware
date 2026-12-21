"""Offline tests for catalogue parsing, signing and per-device controls."""
import importlib
import pathlib
import sys
import types
import unittest
from unittest.mock import AsyncMock

# Isolate API from Home Assistant's integration bootstrap.
module = types.ModuleType("fp2")
module.__path__ = [str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "aqara_fp2_firmware")]
sys.modules["fp2"] = module
api = importlib.import_module("fp2.api")


class ApiTests(unittest.IsolatedAsyncioTestCase):
    def test_signature(self):
        import hashlib
        headers = {"Time": "123", "Nonce": "ABC", "Keyid": "K", "Appid": "ID", "Accesstoken": "TOKEN"}
        expected = hashlib.md5(b"accesstoken=token&appid=id&keyid=k&nonce=abc&time=123key").hexdigest()
        self.assertEqual(api.sign_headers(headers, "KEY"), expected)

    def test_versions(self):
        self.assertGreater(api.version_key("1.3.10"), api.version_key("1.3.6"))
        self.assertGreater(api.version_key("1.3.6_0003.0100"), api.version_key("1.3.6_0003.0099"))
        self.assertEqual(api.version_key("1.3.6.0"), api.version_key("1.3.6"))

    def test_catalogue(self):
        self.assertEqual(api.newest_release([
            {"state": 1, "firmwareVersion": "3.0.0"},
            {"state": 2, "firmwareVersion": "1.3.7", "updateLog": "Fixes"},
            {"state": 2, "firmwareVersion": "1.3.5"},
            {"state": 2, "firmwareVersion": "invalid"},
        ], "1.3.6"), ("1.3.7", "Fixes"))
        self.assertEqual(api.newest_release([], "1.3.6"), ("1.3.6", None))

    async def test_exact_device_and_upgrade(self):
        did = "lumi1.000000000001"
        client = api.AqaraClient(None, {"region": "EU", "did": did})
        client.request = AsyncMock(return_value={"data": [{"did": did, "model": api.MODEL, "firmwareVersion": "1.3.6"}]})
        self.assertEqual((await client.device())["did"], did)
        client.request.return_value = {"data": [{"did": did, "model": "other", "firmwareVersion": "1.3.6"}]}
        with self.assertRaises(api.DeviceError):
            await client.device()
        client.request.return_value = []
        await client.upgrade()
        client.request.assert_awaited_with("write.ota.upgrade", {"dids": [did]})
        client.request.return_value = [{"did": did, "code": 602}]
        with self.assertRaises(api.AqaraError):
            await client.upgrade()

    async def test_progress(self):
        did = "lumi1.000000000001"
        client = api.AqaraClient(None, {"region": "EU", "did": did})
        client.request = AsyncMock(return_value=[{"did": "other", "status": 0}, {"did": did, "status": 1, "progress": 42}])
        self.assertEqual(await client.status(), (1, 42))
        client.request.return_value = []
        self.assertEqual(await client.status(), (3, None))


if __name__ == "__main__":
    unittest.main()
