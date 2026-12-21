"""Client for the documented Aqara Open API. No firmware binaries or app secrets."""
from __future__ import annotations

import asyncio
import hashlib
import re
import secrets
import time
from dataclasses import dataclass

import aiohttp

from .const import MODEL, REGIONS


class AqaraError(Exception):
    """Sanitized API failure."""


class AuthError(AqaraError):
    """Account authorization needs renewal."""


class DeviceError(AqaraError):
    """The selected device is not an authorized FP2."""


def sign_headers(headers: dict[str, str], app_key: str) -> str:
    """Implement Aqara's documented MD5 request signature."""
    names = ("Accesstoken", "Appid", "Keyid", "Nonce", "Time")
    source = "&".join(f"{key}={headers[key]}" for key in names if key in headers)
    return hashlib.md5((source + app_key).lower().encode()).hexdigest()


def version_key(version: str) -> tuple[int, ...]:
    """Compare Aqara numeric firmware versions including build suffixes."""
    if not isinstance(version, str) or not re.fullmatch(r"\d+(?:[._]\d+)*", version):
        raise ValueError("Unrecognized firmware version")
    parts = [int(part) for part in re.split(r"[._]", version)]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def newest_release(releases: list, installed: str) -> tuple[str, str | None]:
    """Return the newest published model release, never a downgrade."""
    try:
        current = version_key(installed)
    except ValueError as exc:
        raise AqaraError("Unknown installed firmware format") from exc
    selected = (current, installed, None)
    if not isinstance(releases, list):
        raise AqaraError("Invalid firmware catalogue")
    for item in releases:
        if not isinstance(item, dict) or item.get("state") != 2:
            continue
        version = item.get("firmwareVersion")
        try:
            key = version_key(version)
        except ValueError:
            continue
        if key > selected[0]:
            notes = item.get("updateLog")
            selected = (key, version, notes if isinstance(notes, str) else None)
    return selected[1], selected[2]


@dataclass(frozen=True)
class Snapshot:
    installed: str
    latest: str
    online: bool
    status: int
    progress: int | None
    notes: str | None


class AqaraClient:
    def __init__(self, session, data, save_tokens=None):
        self.session = session
        self.data = dict(data)
        self.save_tokens = save_tokens
        self.lock = asyncio.Lock()
        self.url = f"https://{REGIONS[self.data['region']]}/v3.0/open/api"

    async def request(self, intent, data, *, authorized=True):
        """Sign each request; keep tokens off the URL and do not follow redirects."""
        async with self.lock:
            if authorized and time.time() >= self.data.get("expires_at", 0) - 300:
                await self._refresh()
            return await self._request(intent, data, authorized)

    async def _request(self, intent, data, authorized):
        headers = {
            "Appid": self.data["app_id"],
            "Keyid": self.data["key_id"],
            "Nonce": secrets.token_hex(16),
            "Time": str(int(time.time() * 1000)),
            "Lang": "en",
        }
        if authorized:
            headers["Accesstoken"] = self.data["access_token"]
        headers["Sign"] = sign_headers(headers, self.data["app_key"])
        try:
            async with self.session.post(
                self.url, headers=headers, json={"intent": intent, "data": data},
                timeout=aiohttp.ClientTimeout(total=25), allow_redirects=False,
            ) as response:
                if response.status == 401:
                    raise AuthError("Aqara authorization rejected")
                if response.status != 200:
                    raise AqaraError(f"Aqara HTTP {response.status}")
                result = await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError):
            raise AqaraError("Aqara connection or response error") from None
        if not isinstance(result, dict):
            raise AqaraError("Unexpected Aqara response")
        code = result.get("code")
        if code in (108, 109):
            raise AuthError("Aqara access token expired or missing")
        if code != 0:
            raise AqaraError(f"Aqara rejected request (code {code if isinstance(code, int) else 'unknown'})")
        return result.get("result")

    def apply_tokens(self, result):
        try:
            access = result["accessToken"]
            refresh = result["refreshToken"]
            expiry = int(result["expiresIn"])
            if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh or expiry <= 300:
                raise ValueError
        except (TypeError, KeyError, ValueError):
            raise AuthError("Invalid token response") from None
        self.data.update(access_token=access, refresh_token=refresh, expires_at=time.time() + expiry)
        if self.save_tokens:
            self.save_tokens({k: self.data[k] for k in ("access_token", "refresh_token", "expires_at")})

    async def _refresh(self):
        if not self.data.get("refresh_token"):
            raise AuthError("No Aqara refresh token")
        try:
            result = await self._request("config.auth.refreshToken", {"refreshToken": self.data["refresh_token"]}, False)
        except AqaraError as exc:
            if isinstance(exc, AuthError):
                raise
            raise AqaraError("Aqara token refresh failed; check authorization or retry later") from None
        self.apply_tokens(result)

    async def send_code(self):
        await self.request("config.auth.getAuthCode", {
            "account": self.data["account"], "accountType": 0, "accessTokenValidity": "30d",
        }, authorized=False)

    async def authorize(self, code):
        result = await self.request("config.auth.getToken", {
            "account": self.data["account"], "accountType": 0, "authCode": code,
        }, authorized=False)
        self.apply_tokens(result)

    async def device(self):
        did = self.data["did"]
        result = await self.request("query.device.info", {"dids": [did], "pageNum": 1, "pageSize": 1})
        rows = result.get("data") if isinstance(result, dict) else None
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise DeviceError("Device not found in authorized account")
        device = rows[0]
        if device.get("did") != did or device.get("model") != MODEL:
            raise DeviceError("Device is not an Aqara FP2")
        if not isinstance(device.get("firmwareVersion"), str) or not device["firmwareVersion"]:
            raise DeviceError("Device firmware is not reported")
        return device

    async def status(self):
        did = self.data["did"]
        items = await self.request("query.ota.upgrade", {"dids": [did]})
        if not isinstance(items, list):
            raise AqaraError("Unexpected upgrade status response")
        for item in items:
            if isinstance(item, dict) and item.get("did") == did:
                status = item.get("status", 3)
                progress = item.get("progress")
                if status not in (0, 1, 2, 3, 4):
                    status = 3
                if type(progress) is not int or not 0 <= progress <= 100:
                    progress = None
                return status, progress
        return 3, None

    async def snapshot(self):
        device = await self.device()
        releases = await self.request("query.ota.firmware", {"model": MODEL})
        installed = device["firmwareVersion"]
        latest, notes = newest_release(releases, installed)
        status, progress = await self.status()
        return Snapshot(installed, latest, device.get("state") == 1, status, progress, notes)

    async def upgrade(self):
        """Ask Aqara to choose and install the firmware for this exact DID."""
        result = await self.request("write.ota.upgrade", {"dids": [self.data["did"]]})
        # The documented result lists failed devices; success is an empty list.
        if not isinstance(result, list):
            raise AqaraError("Unexpected response; upgrade acceptance is unknown")
        if result:
            raise AqaraError("Aqara reported that the upgrade could not be started")
