"""Offline tests. No network or physical devices are touched."""
import importlib.util
import io
import json
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / "tools" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


local = load("homekit_probe")
mcp = load("aqara_mcp_probe")


class Reply(io.BytesIO):
    def __init__(self, content, mime):
        super().__init__(content)
        self.headers = Message()
        self.headers["Content-Type"] = mime


class ProbeTests(unittest.TestCase):
    def test_local_allowlist(self):
        chars = [
            {"type": uuid, "iid": index, "perms": ["pr", "pw", "SECRET"], "format": "string",
             "value": "1.3.6" if name == "firmware" else "PRIVATE"}
            for index, (uuid, name) in enumerate(local.CHARACTERISTICS.items())
        ]
        data = {"pairing": "SECRET", "accessories": [{"services": [{"type": local.SERVICE,
                 "iid": 80, "characteristics": chars}]}]}
        result = local.inspect(data)
        self.assertTrue(result["service_found"])
        encoded = json.dumps(result)
        self.assertNotIn("SECRET", encoded)
        self.assertNotIn("PRIVATE", encoded)
        self.assertIn("1.3.6", encoded)

    def test_no_service(self):
        self.assertFalse(local.inspect({"name": "FP2"})["service_found"])

    def test_json_response(self):
        result = mcp.parse_response(Reply(b'{"jsonrpc":"2.0","id":4,"result":{}}', "application/json"), 4)
        self.assertEqual(result["id"], 4)

    def test_sse_response(self):
        result = mcp.parse_response(Reply(b'event: message\ndata: {"method":"notice"}\n\nevent: message\ndata: {"id":5,"result":{"ok":true}}\n\n', "text/event-stream"), 5)
        self.assertTrue(result["result"]["ok"])

    def test_no_write_even_if_called_directly(self):
        probe = mcp.ReadOnlyProbe("fake-token")
        probe.opener = Mock()
        with self.assertRaises(mcp.ProbeError):
            probe._post("tools/call", {"name": mcp.UPGRADE, "arguments": {"device_ids": ["unit"]}})
        with self.assertRaises(mcp.ProbeError):
            probe._post("tools/call", {"name": mcp.INQUIRY, "arguments": {"device_ids": []}})
        probe.opener.open.assert_not_called()

    def test_inquiry_requires_schema(self):
        probe = mcp.ReadOnlyProbe("fake-token")
        probe._post = Mock()
        with self.assertRaises(mcp.ProbeError):
            probe.inquiry("unit", {})
        probe._post.assert_not_called()
        probe.inquiry("unit", {mcp.INQUIRY: {"inputSchema": {"properties": {"device_ids": {}}}}})
        probe._post.assert_called_once_with("tools/call", {"name": mcp.INQUIRY, "arguments": {"device_ids": ["unit"]}})

    def test_redaction(self):
        answer = {"device_id": "unit", "deviceName": "PRIVATE", "firmwareVersion": "1.3.6_0003.0099",
                  "status": "online", "content": [{"text": '{"email":"secret@example.org","progress":42}'}]}
        report = json.dumps(mcp.shape(answer, "unit"))
        self.assertIn("1.3.6_0003.0099", report)
        self.assertIn("<requested-device-id>", report)
        self.assertNotIn("PRIVATE", report)
        self.assertNotIn("secret@example.org", report)


if __name__ == "__main__":
    unittest.main()
