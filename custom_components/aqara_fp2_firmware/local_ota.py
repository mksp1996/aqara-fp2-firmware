"""Experimental, account-free FP2 HomeKit OTA primitives.

The vendor write sequence is unverified. Only a strictly newer main firmware
with matching public metadata is accepted. Never infer radar firmware from HAP.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from .const import MODEL, MODELS

INFO = "0000003E-0000-1000-8000-0026BB765291"
OTA = "9715BF53-AB63-4449-8DC7-2785D617390A"
UUIDS = {
    "manufacturer": "00000020-0000-1000-8000-0026BB765291",
    "product": "00000021-0000-1000-8000-0026BB765291",
    "hardware": "00000053-0000-1000-8000-0026BB765291",
    "status": "7D943F6A-E052-4E96-A176-D17BF00E32CB",
    "url": "A45EFD52-0DB5-4C1A-9727-513FBCD8185F",
    "checksum": "40F0124A-579D-40E4-865E-0EF6740EA64B",
    "firmware": "96BF5F20-2996-4DB6-8D65-0E36314BCB6D",
    "model": "36B7A28B-3200-4783-A3FB-6714F11B1417",
}
READ = ("manufacturer", "product", "hardware", "status", "firmware", "model")
REGION_CODES = ("au", "cn", "eu", "kr", "ru", "us")
MAX_BYTES = 16 * 1024 * 1024
CONFIRMATION = "EXPERIMENTAL OTA"
ARCHIVE = "https://raw.githubusercontent.com/absent42/Aqara-Firmware-Archive/main/Presence%20Sensor%20FP2"
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:_\d+(?:\.\d+)?)?")
MAIN_RELEASE = re.compile(r"\d+\.\d+\.\d+_\d+")


class OtaError(Exception):
    """Sanitized failure; do not reveal pairing secrets or signed URLs."""


@dataclass(frozen=True)
class Map:
    aid: int
    iids: dict[str, int]
    url_limit: int
    checksum_limit: int


@dataclass(frozen=True)
class Device:
    product: str
    hardware: str
    firmware: str
    status: int


@dataclass(frozen=True)
class Release:
    version: str
    md5: str
    size: int
    notes: str | None


def base_version(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not (m := VERSION.fullmatch(value)):
        raise OtaError("Unsupported firmware version format")
    return tuple(int(v) for v in m.groups())


def discover(accessories: list) -> list[Map]:
    """Find only FP2 accessories with the exact custom service and permissions."""
    maps = []
    for accessory in accessories:
        if not isinstance(accessory, dict) or type(accessory.get("aid")) is not int:
            continue
        by_service = {}
        for service in accessory.get("services", []):
            if isinstance(service, dict):
                typ = str(service.get("type", "")).upper()
                if typ in by_service:
                    by_service[typ] = None  # ambiguous
                else:
                    by_service[typ] = service
        if not by_service.get(INFO) or not by_service.get(OTA):
            continue
        chars = {}
        for key, uuid in UUIDS.items():
            service = by_service[INFO if key in {"manufacturer", "product", "hardware"} else OTA]
            hits = [c for c in service.get("characteristics", [])
                    if isinstance(c, dict) and str(c.get("type", "")).upper() == uuid]
            if len(hits) != 1:
                break
            c = hits[0]
            if type(c.get("iid")) is not int or c["iid"] <= 0:
                break
            if key in READ and "pr" not in c.get("perms", []):
                break
            if key not in READ and ("pw" not in c.get("perms", []) or c.get("format") != "string"):
                break
            chars[key] = c
        if len(chars) != len(UUIDS):
            continue
        if str(chars["manufacturer"].get("value", "")).lower() != "aqara" or chars["product"].get("value") not in MODELS:
            continue
        if chars["model"].get("value") != MODEL:
            continue
        iids = {key: c["iid"] for key, c in chars.items()}
        if len(set(iids.values())) != len(iids):
            continue
        url_limit = chars["url"].get("maxLen", 64)
        checksum_limit = chars["checksum"].get("maxLen", 64)
        if type(url_limit) is not int or type(checksum_limit) is not int or url_limit <= 0 or checksum_limit < 32:
            continue
        maps.append(Map(accessory["aid"], iids, min(url_limit, 256), checksum_limit))
    if len({m.aid for m in maps}) != len(maps):
        raise OtaError("Ambiguous accessory ID")
    return maps


async def read_device(pairing, mapping: Map) -> Device:
    """Read live characteristic values, not the cached diagnostic export."""
    keys = [(mapping.aid, mapping.iids[name]) for name in READ]
    reply = await pairing.get_characteristics(keys)
    if not isinstance(reply, dict):
        raise OtaError("Invalid HomeKit read response")
    values = {}
    for name in READ:
        item = reply.get((mapping.aid, mapping.iids[name]))
        if not isinstance(item, dict) or item.get("status", 0) != 0 or "value" not in item:
            raise OtaError("HomeKit characteristic not readable")
        values[name] = item["value"]
    if str(values["manufacturer"]).lower() != "aqara" or values["product"] not in MODELS or values["model"] != MODEL:
        raise OtaError("HomeKit device identity does not match FP2")
    if type(values["status"]) is not int or not isinstance(values["hardware"], str):
        raise OtaError("Invalid live device data")
    base_version(values["firmware"])
    return Device(values["product"], values["hardware"], values["firmware"], values["status"])


def catalogue_version(readme: str, region: str) -> str:
    """Parse only the per-region latest main release from the archive README."""
    if region not in REGION_CODES:
        raise OtaError("Unsupported region")
    lines = [line for line in readme.splitlines() if line.startswith("- Latest:")]
    if len(lines) != 1:
        raise OtaError("Archive latest release list unavailable")
    pattern = rf"(?:^|[ ,]){region}: \[(\d+\.\d+\.\d+_\d+)\]\(lumi\.motion\.agl001/\1/\)"
    hits = re.findall(pattern, lines[0])
    if len(hits) != 1:
        raise OtaError("No matching regional main firmware release")
    return hits[0]


def validate_release(payload: dict, version: str, region: str) -> Release:
    if not isinstance(payload, dict) or not MAIN_RELEASE.fullmatch(version):
        raise OtaError("Invalid main firmware release")
    if payload.get("model") != MODEL or payload.get("firmwareVersion") != version:
        raise OtaError("Firmware model or version does not match")
    regions = payload.get("regions")
    if not isinstance(regions, list) or region not in regions:
        raise OtaError("Firmware region does not match")
    md5, size = payload.get("firmwareMD5"), payload.get("fileSize")
    if not isinstance(md5, str) or not re.fullmatch(r"[a-fA-F0-9]{32}", md5):
        raise OtaError("Missing or invalid archive MD5")
    if type(size) is not int or not 1 <= size <= MAX_BYTES:
        raise OtaError("Missing or invalid firmware size")
    notes = payload.get("releaseNotes")
    return Release(version, md5.lower(), size, notes[:255] if isinstance(notes, str) else None)


def source_url(value: str) -> str:
    """Accept only a direct, credential-free HTTPS Aqara CDN URL."""
    try:
        p = urlsplit(value)
        valid = (
            p.scheme == "https" and p.hostname == "cdn.aqara.com"
            and p.port in (None, 443) and p.username is None and p.password is None
            and not p.query and not p.fragment
            and p.path.startswith("/cdn/opencloud-product/")
            and not re.search(r"[\\\s%]", p.path)
            and all(part not in (".", "..") for part in p.path.split("/"))
            and len(value) <= 1024
        )
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise OtaError("Use a direct HTTPS firmware URL from cdn.aqara.com (no redirects or query parameters)")
    return value


def lan_url(value: str) -> str:
    """Only an explicit RFC1918 LAN IPv4 HA HTTP(S) base URL."""
    try:
        p = urlsplit(value)
        ip = ipaddress.IPv4Address(p.hostname)
        private = any(ip in ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
        valid = (private and p.scheme in ("http", "https") and p.username is None
                 and p.password is None and p.path in ("", "/") and not p.query and not p.fragment
                 and p.port != 0 and not re.search(r"\s", value))
    except (ValueError, TypeError, AttributeError):
        valid = False
    if not valid:
        raise OtaError("Enter Home Assistant's private LAN IPv4 base URL, e.g. http://192.168.1.10:8123")
    return value.rstrip("/")


def validate_install(device: Device, release: Release, requested: str, enabled: bool, confirmation: str, previous: str | None):
    if not enabled or confirmation != CONFIRMATION:
        raise OtaError("Experimental OTA must be enabled and explicitly confirmed")
    if device.product != "PS-S02E" or device.hardware != "1.0.0":
        raise OtaError("Experimental writes restricted to PS-S02E hardware 1.0.0")
    if requested != release.version or not MAIN_RELEASE.fullmatch(requested):
        raise OtaError("Requested version does not match current archive release")
    # -1 is the observed idle value, not a documented manufacturer state.
    if device.status != -1:
        raise OtaError("HomeKit status is not the observed idle value (-1); no write")
    if base_version(release.version) <= base_version(device.firmware):
        raise OtaError("No strictly newer main version; same-base builds and radar OTA are not supported")
    if previous is not None and base_version(device.firmware) < base_version(previous):
        raise OtaError("Earlier OTA attempt is unresolved; verify hardware before attempting again")


def verify_image(data: bytes, release: Release) -> None:
    if len(data) != release.size or hashlib.md5(data, usedforsecurity=False).hexdigest() != release.md5:
        raise OtaError("Firmware size or MD5 differs from archive metadata")


class StageStore:
    """Short-lived high-entropy download URLs. Only verified firmware bytes."""

    def __init__(self):
        self.items: dict[str, tuple[float, bytes]] = {}

    def _purge(self):
        now = time.monotonic()
        for token, (deadline, _) in list(self.items.items()):
            if deadline <= now:
                self.items.pop(token, None)

    def stage(self, data: bytes, release: Release, base: str, limit: int) -> str:
        verify_image(data, release)
        self._purge()
        if len(self.items) >= 2:
            raise OtaError("Two firmware images are already staged; wait for expiration")
        token = secrets.token_urlsafe(16)
        url = lan_url(base) + "/api/fp2-ota/" + token
        if len(url.encode("ascii")) > limit:
            raise OtaError("Local download URL exceeds device characteristic length limit")
        self.items[token] = (time.monotonic() + 1800, data)
        return url

    def get(self, token: str) -> bytes | None:
        self._purge()
        item = self.items.get(token)
        return item[1] if item else None


async def write_ota(pairing, mapping: Map, url: str, release: Release) -> None:
    """Real HAP write; sequence is a hypothesis, never report installation here."""
    if len(url.encode("ascii")) > mapping.url_limit or len(release.md5) > mapping.checksum_limit:
        raise OtaError("OTA characteristic length exceeded")
    # Put both characteristics in one request, checksum first. Device behavior
    # and processing order are not documented; no retry or fallback is safe.
    pairs = [(mapping.aid, mapping.iids["checksum"], release.md5),
             (mapping.aid, mapping.iids["url"], url)]
    response = await pairing.put_characteristics(pairs)
    if not isinstance(response, dict):
        raise OtaError("HomeKit write result unknown; inspect sensor, do not retry")
    if any(key not in {(aid, iid) for aid, iid, _ in pairs} or not isinstance(item, dict) or item.get("status") != 0
           for key, item in response.items()):
        raise OtaError("HomeKit reported an OTA write error; partial write possible, do not retry")
