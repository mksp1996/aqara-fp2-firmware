#!/usr/bin/env python3
"""Offline, allowlisted inspection of Home Assistant HomeKit diagnostic JSON.

No network, no pairing credentials, no writes to the accessory.
"""
import argparse
import json
import re
from pathlib import Path

SERVICE = "9715BF53-AB63-4449-8DC7-2785D617390A"
CHARACTERISTICS = {
    "7D943F6A-E052-4E96-A176-D17BF00E32CB": "status",
    "A45EFD52-0DB5-4C1A-9727-513FBCD8185F": "url",
    "40F0124A-579D-40E4-865E-0EF6740EA64B": "checksum",
    "96BF5F20-2996-4DB6-8D65-0E36314BCB6D": "firmware",
    "36B7A28B-3200-4783-A3FB-6714F11B1417": "model",
    "F5329CB1-A50B-4225-BA9B-331449E7F7A9": "iot_platform",
}
ALLOWED_PERMS = {"pr", "pw", "ev", "hd", "aa", "tw", "wr", "r", "w", "e", "h"}
ALLOWED_FORMATS = {"bool", "int", "uint8", "uint16", "uint32", "uint64", "float", "string", "data", "tlv8"}


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def inspect(data):
    services = []
    for obj in walk(data):
        if str(obj.get("type", "")).upper() != SERVICE:
            continue
        chars = []
        for char in obj.get("characteristics", []):
            if not isinstance(char, dict):
                continue
            uuid = str(char.get("type", "")).upper()
            name = CHARACTERISTICS.get(uuid)
            if name is None:
                continue
            info = {"name": name, "uuid": uuid}
            if type(char.get("iid")) is int:
                info["iid"] = char["iid"]
            fmt = char.get("format")
            if isinstance(fmt, str) and fmt in ALLOWED_FORMATS:
                info["format"] = fmt
            perms = char.get("perms", [])
            if isinstance(perms, list):
                info["perms"] = [p for p in perms if isinstance(p, str) and p in ALLOWED_PERMS]
            value = char.get("value")
            # Deliberately never export write-only URL or checksum values.
            if name in {"status", "iot_platform"} and type(value) is int:
                info["value"] = value
            elif name == "firmware" and isinstance(value, str) and re.fullmatch(r"\d+(?:[._]\d+){1,6}", value):
                info["value"] = value
            elif name == "model" and value == "lumi.motion.agl001":
                info["value"] = value
            chars.append(info)
        s = {"service_uuid": SERVICE, "characteristics": chars}
        if type(obj.get("iid")) is int:
            s["service_iid"] = obj["iid"]
        services.append(s)
    return {
        "probe": "homekit-fp2-read-only",
        "service_found": bool(services),
        "services": services,
        "interpretation": "Service presence does not prove a working or safe OTA installation.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("diagnostics", type=Path, help="Local Home Assistant diagnostics JSON")
    args = parser.parse_args()
    try:
        if args.diagnostics.stat().st_size > 32_000_000:
            raise ValueError("File too large")
        data = json.loads(args.diagnostics.read_text(encoding="utf-8-sig"))
        print(json.dumps(inspect(data), indent=2, ensure_ascii=False))
    except (OSError, ValueError, RecursionError, TypeError):
        parser.exit(1, "Could not read diagnostics JSON. No data was exported.\n")


if __name__ == "__main__":
    main()
