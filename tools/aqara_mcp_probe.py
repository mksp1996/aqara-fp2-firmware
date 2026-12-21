#!/usr/bin/env python3
"""Read-only live diagnostic for the official Aqara MCP firmware endpoint.

No installation, no HomeKit changes, no token files. Python standard library only.
"""
import argparse
import getpass
import json
import re
import sys
import urllib.error
import urllib.request

URL = "https://agent.aqara.com/open/mcp"
INQUIRY = "device_firmware_inquiry"
UPGRADE = "device_firmware_upgrade"
MAX_BYTES = 2_000_000
PROTOCOLS = {"2025-03-26", "2025-06-18", "2025-11-25"}


class ProbeError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse_response(response, expected_id):
    """Handle JSON or MCP Streamable HTTP SSE, ignoring unrelated notifications."""
    content_type = response.headers.get_content_type()
    if content_type == "application/json":
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ProbeError("Response exceeds size limit")
        result = json.loads(data)
        if not isinstance(result, dict) or result.get("id") != expected_id:
            raise ProbeError("Unexpected JSON-RPC response")
        return result
    if content_type != "text/event-stream":
        raise ProbeError("Unexpected response content type")
    chunks = []
    count = 0
    while True:
        line = response.readline(MAX_BYTES + 1)
        if not line:
            break
        count += len(line)
        if count > MAX_BYTES:
            raise ProbeError("Response exceeds size limit")
        line = line.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            chunks.append(line[5:].lstrip(b" "))
        elif not line and chunks:
            event = json.loads(b"\n".join(chunks))
            chunks = []
            if isinstance(event, dict) and event.get("id") == expected_id:
                return event
    raise ProbeError("MCP event stream ended without a matching response")


class ReadOnlyProbe:
    def __init__(self, token):
        if not token or any(c in token for c in "\r\n"):
            raise ProbeError("Invalid token")
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())
        self.session = None
        self.protocol = None
        self.counter = 0

    def _post(self, method, params=None, *, notification=False):
        if method not in {"initialize", "notifications/initialized", "tools/list", "tools/call"}:
            raise ProbeError("Method not allowed")
        if method == "tools/call":
            if not isinstance(params, dict) or params.get("name") != INQUIRY:
                raise ProbeError("Only firmware inquiry is permitted")
            args = params.get("arguments")
            ids = args.get("device_ids") if isinstance(args, dict) else None
            if not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str) or not ids[0]:
                raise ProbeError("Only one explicit device may be queried")
            if set(args) != {"device_ids"}:
                raise ProbeError("No broader query filters permitted")
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notification:
            self.counter += 1
            msg["id"] = self.counter
        headers = {
            "Authorization": "Bearer " + self.token,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.protocol:
            headers["MCP-Protocol-Version"] = self.protocol
        request = urllib.request.Request(URL, data=json.dumps(msg).encode(), headers=headers, method="POST")
        try:
            with self.opener.open(request, timeout=30) as response:
                sid = response.headers.get("Mcp-Session-Id")
                if method == "initialize" and sid:
                    self.session = sid
                if notification:
                    return None
                result = parse_response(response, msg["id"])
        except urllib.error.HTTPError as error:
            raise ProbeError(f"Aqara returned HTTP {error.code}") from None
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            raise ProbeError("Connection failed or invalid response") from None
        if "error" in result:
            code = result["error"].get("code") if isinstance(result["error"], dict) else None
            raise ProbeError(f"JSON-RPC error {code if type(code) is int else 'unknown'}")
        if "result" not in result:
            raise ProbeError("Missing JSON-RPC result")
        return result["result"]

    def connect(self):
        result = self._post("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "fp2-read-only-probe", "version": "0.1.0"},
        })
        if not isinstance(result, dict) or result.get("protocolVersion") not in PROTOCOLS:
            raise ProbeError("Unsupported MCP protocol")
        self.protocol = result["protocolVersion"]
        self._post("notifications/initialized", notification=True)

    def firmware_tools(self):
        found = {}
        cursor = None
        seen = set()
        for _ in range(20):
            result = self._post("tools/list", {"cursor": cursor} if cursor else {})
            if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
                raise ProbeError("Invalid tools/list result")
            for tool in result["tools"]:
                if isinstance(tool, dict) and tool.get("name") in {INQUIRY, UPGRADE}:
                    found[tool["name"]] = tool
            cursor = result.get("nextCursor")
            if not cursor:
                return found
            if not isinstance(cursor, str) or cursor in seen:
                raise ProbeError("Invalid tool catalogue pagination")
            seen.add(cursor)
        raise ProbeError("Tool catalogue exceeds page limit")

    def inquiry(self, did, tools):
        schema = tools.get(INQUIRY, {}).get("inputSchema", {})
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "device_ids" not in props:
            raise ProbeError("Server did not advertise a per-device firmware inquiry")
        return self._post("tools/call", {"name": INQUIRY, "arguments": {"device_ids": [did]}})


# Only show known types, redacted values, firmware versions, safe status enums.
# The separate raw result (optional, local) is not meant to be shared.
VERSION = re.compile(r"\d+(?:[._]\d+){1,6}")
STATUS = {"online", "offline", "unknown", "success", "failed", "upgrading", "waiting", "available", "unavailable", "true", "false", "up_to_date"}
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,80}")


def shape(value, did, key=""):
    if isinstance(value, dict):
        return {(k if isinstance(k, str) and KEY.fullmatch(k) and k != did else "<redacted-key>"):
                shape(v, did, k.lower() if isinstance(k, str) else "")
                for k, v in value.items()}
    if isinstance(value, list):
        return [shape(v, did, key) for v in value[:50]]
    if value is None or type(value) is bool:
        return value
    if isinstance(value, str):
        if value == did:
            return "<requested-device-id>"
        if ("version" in key or "firmware" in key) and VERSION.fullmatch(value):
            return value
        if value in {"PS-S02E", "PS-S02D", "lumi.motion.agl001"}:
            return value
        if value.lower() in STATUS:
            return value.lower()
        if key == "text":
            try:
                parsed = json.loads(value)
            except ValueError:
                return {"format": "plain text", "contains_requested_id": did in value}
            if isinstance(parsed, (dict, list)):
                return {"format": "JSON text", "value": shape(parsed, did)}
        return "<redacted-string>"
    if type(value) is int and key in {"status", "code", "progress", "isonline", "online"} and 0 <= value <= 1000:
        return value
    return "<redacted-value>"


def schema_summary(tool):
    schema = tool.get("inputSchema", {})
    properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
    return {
        "parameters": list(properties) if isinstance(properties, dict) else [],
        "required": schema.get("required", []) if isinstance(schema, dict) else [],
        "output_schema_present": isinstance(tool.get("outputSchema"), dict),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show-local-result", action="store_true", help="Show raw cloud response locally (do not share)")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.exit(1, "Use an interactive terminal so the key is not echoed.\n")
    print("READ ONLY. No firmware is installed. Log in at https://agent.aqara.com/login first.")
    token = getpass.getpass("Aqara Agent API key (hidden): ").strip()
    did = input("Exact FP2 device ID from your Aqara account: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{2,100}", did):
        parser.exit(1, "Invalid device ID.\n")
    try:
        probe = ReadOnlyProbe(token)
        probe.connect()
        tools = probe.firmware_tools()
        report = {"probe": "aqara-mcp-read-only", "protocol": probe.protocol,
                  "tools": {name: schema_summary(tool) for name, tool in tools.items()}}
        if INQUIRY in tools:
            result = probe.inquiry(did, tools)
            report["inquiry"] = shape(result, did)
            report["inquiry_error"] = result.get("isError") if isinstance(result, dict) else None
            if args.show_local_result:
                print("\nPRIVATE RESULT — do not share:", file=sys.stderr)
                print(json.dumps(result, indent=2, ensure_ascii=False).replace(token, "<token>"), file=sys.stderr)
        else:
            report["inquiry"] = "Not advertised by server"
        print(json.dumps(report, indent=2, ensure_ascii=False))
        print("Review the report before sharing. No write request was issued.", file=sys.stderr)
    except ProbeError as error:
        parser.exit(1, f"Probe stopped: {error}\n")


if __name__ == "__main__":
    main()
