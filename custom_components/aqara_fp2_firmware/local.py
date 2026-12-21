"""Home Assistant adapter, public catalogue and experimental local image serving."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import timedelta

from aiohttp import ClientError, ClientTimeout, web
from homeassistant.components.homekit_controller.const import KNOWN_DEVICES
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .local_ota import (
    ARCHIVE, MAX_BYTES, Device, Map, OtaError, Release, StageStore,
    base_version, catalogue_version, discover, lan_url, read_device,
    source_url, validate_install, validate_release, verify_image, write_ota,
)

_LOGGER = logging.getLogger(__name__)


def connection_for(hass, entry_id):
    hk = hass.config_entries.async_get_entry(entry_id)
    if not hk or hk.domain != "homekit_controller" or hk.state is not ConfigEntryState.LOADED:
        raise OtaError("Existing HomeKit Device entry is not loaded")
    connection = hass.data.get(KNOWN_DEVICES, {}).get(hk.data.get("AccessoryPairingID"))
    if connection is None or connection.config_entry.entry_id != hk.entry_id:
        raise OtaError("HomeKit connection not available")
    if str(connection.pairing.transport).lower().split(".")[-1] != "ip":
        raise OtaError("Only HomeKit IP devices are supported")
    return connection


def selected(hass, entry_id, aid):
    connection = connection_for(hass, entry_id)
    maps = [item for item in discover(connection.entity_map.serialize()) if item.aid == aid]
    if len(maps) != 1:
        raise OtaError("Expected FP2 OTA service not found on selected accessory")
    return connection, maps[0]


def candidates(hass):
    result = {}
    for hk in hass.config_entries.async_entries("homekit_controller"):
        try:
            connection = connection_for(hass, hk.entry_id)
            for mapping in discover(connection.entity_map.serialize()):
                result[f"{hk.entry_id}:{mapping.aid}"] = f"{hk.title} (FP2, AID {mapping.aid})"
        except (OtaError, AttributeError, TypeError, ValueError):
            continue
    return result


class FirmwareView(HomeAssistantView):
    """Serve only an immutable, verified, public firmware image with a secret token."""
    url = "/api/fp2-ota/{token}"
    name = "api:aqara_fp2_firmware:staged"
    requires_auth = False

    def __init__(self, store):
        self.store = store

    async def get(self, request, token):
        data = self.store.get(token)
        if data is None:
            raise web.HTTPNotFound()
        headers = {"Cache-Control": "no-store", "Accept-Ranges": "bytes"}
        # ESP HTTP download clients may request a single byte range.
        range_value = request.headers.get("Range")
        if range_value:
            import re
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", range_value)
            if not match:
                raise web.HTTPRequestRangeNotSatisfiable(headers={"Content-Range": f"bytes */{len(data)}"})
            try:
                start = int(match[1])
                end = min(int(match[2]) if match[2] else len(data)-1, len(data)-1)
            except ValueError:
                raise web.HTTPRequestRangeNotSatisfiable(headers={"Content-Range": f"bytes */{len(data)}"}) from None
            if not 0 <= start <= end:
                raise web.HTTPRequestRangeNotSatisfiable(headers={"Content-Range": f"bytes */{len(data)}"})
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
            return web.Response(body=data[start:end+1], status=206, content_type="application/octet-stream", headers=headers)
        return web.Response(body=data, content_type="application/octet-stream", headers=headers)

    async def head(self, request, token):
        data = self.store.get(token)
        if data is None:
            raise web.HTTPNotFound()
        return web.Response(headers={"Content-Length": str(len(data)), "Cache-Control": "no-store",
                                     "Accept-Ranges": "bytes"}, content_type="application/octet-stream")


async def fetch_bytes(session, url, limit, *, exact_size=None):
    """Bound downloads; no redirects; TLS validation by Home Assistant."""
    try:
        async with session.get(url, timeout=ClientTimeout(total=90), allow_redirects=False) as response:
            if response.status != 200:
                raise OtaError(f"Download HTTP status {response.status}")
            if response.content_length is not None and response.content_length > limit:
                raise OtaError("Download exceeds permitted size")
            chunks = bytearray()
            async for chunk in response.content.iter_chunked(64 * 1024):
                if len(chunks) + len(chunk) > limit:
                    raise OtaError("Download exceeds permitted size")
                chunks.extend(chunk)
            if exact_size is not None and len(chunks) != exact_size:
                raise OtaError("Downloaded firmware size differs from metadata")
            return bytes(chunks)
    except (ClientError, TimeoutError, ValueError):
        raise OtaError("Download failed; no redirect or retry was attempted") from None


async def fetch_release(session, region):
    import json
    readme = await fetch_bytes(session, ARCHIVE + "/README.md", 100_000)
    try:
        version = catalogue_version(readme.decode("utf-8"), region)
        data = await fetch_bytes(session, f"{ARCHIVE}/lumi.motion.agl001/{version}/release.json", 100_000)
        return validate_release(json.loads(data), version, region)
    except (UnicodeError, ValueError):
        raise OtaError("Invalid public archive response") from None


@dataclass(frozen=True)
class Snapshot:
    device: Device
    release: Release | None
    catalogue_error: bool


class LocalCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, stage: StageStore):
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN + " local",
                         update_interval=timedelta(minutes=5))
        self.entry = entry
        self.stage = stage
        self.session = async_get_clientsession(hass)
        self.lock = asyncio.Lock()
        self.release = None
        self.archive_checked = 0.0
        self.catalogue_error = False

    def connection(self):
        return selected(self.hass, self.entry.data["homekit_entry_id"], self.entry.data["aid"])

    def device_info(self):
        conn, mapping = self.connection()
        accessory = conn.entity_map.aid(mapping.aid)
        return DeviceInfo(identifiers={conn.accessory_identifier(accessory)})

    async def _read_live(self):
        conn, mapping = self.connection()
        async with asyncio.timeout(25):
            device = await read_device(conn.pairing, mapping)
        return conn, mapping, device

    async def _async_update_data(self):
        try:
            _, _, device = await self._read_live()
        except Exception:
            # Do not log pairing credentials or HomeKit URLs.
            raise UpdateFailed("Unable to read local FP2 firmware characteristics") from None
        if self.entry.options.get("archive_check", True) and (
            self.archive_checked == 0 or time.monotonic() - self.archive_checked >= 3600
        ):
            self.archive_checked = time.monotonic()
            try:
                self.release = await fetch_release(self.session, self.entry.options.get("region", "eu"))
                self.catalogue_error = False
            except OtaError:
                self.release = None
                self.catalogue_error = True
        pending = self.entry.data.get("attempted_target")
        self.update_interval = timedelta(seconds=30) if pending and base_version(device.firmware) < base_version(pending) else timedelta(minutes=5)
        return Snapshot(device, self.release, self.catalogue_error)

    @property
    def attempt_state(self):
        target = self.entry.data.get("attempted_target")
        if not target:
            return "not_requested"
        if self.data and base_version(self.data.device.firmware) >= base_version(target):
            return "target_main_base_observed"
        return "request_attempted_result_unknown"

    async def experimental_install(self, target_version, download_url, local_base_url, confirmation):
        """One administrator-authorized request; persist a retry guard before writing."""
        async with self.lock:
            try:
                if not self.entry.options.get("experimental", False):
                    raise OtaError("Enable experimental OTA in integration options first")
                if not self.entry.options.get("archive_check", True):
                    raise OtaError("Enable public archive checks to verify the firmware")
                source_url(download_url)
                lan_url(local_base_url)
                release = await fetch_release(self.session, self.entry.options.get("region", "eu"))
                conn, mapping, live = await self._read_live()
                validate_install(live, release, target_version, True, confirmation, self.entry.data.get("attempted_target"))
                payload = await fetch_bytes(self.session, download_url, min(MAX_BYTES, release.size), exact_size=release.size)
                verify_image(payload, release)
                # Revalidate after download, before any write.
                conn, mapping, live = await self._read_live()
                validate_install(live, release, target_version, True, confirmation, self.entry.data.get("attempted_target"))
                staged = self.stage.stage(payload, release, local_base_url, mapping.url_limit)
                self.hass.config_entries.async_update_entry(self.entry, data={**self.entry.data, "attempted_target": target_version})
                # Persist guard across reloads. No fallback sequence and no retries.
                try:
                    async with asyncio.timeout(30):
                        await write_ota(conn.pairing, mapping, staged, release)
                except OtaError:
                    raise
                except Exception:
                    raise OtaError("HomeKit write outcome unknown; do not retry") from None
                finally:
                    self.update_interval = timedelta(seconds=30)
                await self.async_request_refresh()
                # Acceptance is NOT installation success. The only confirmation
                # is a later live read of the target main base version.
            except OtaError as exc:
                raise HomeAssistantError(str(exc)) from None
            except Exception:
                raise HomeAssistantError("Local OTA preflight or transport failed. Check device before retrying.") from None
