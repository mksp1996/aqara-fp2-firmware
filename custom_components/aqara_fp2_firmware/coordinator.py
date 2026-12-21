"""Poll manufacturer data and guard against duplicate upgrade requests."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AqaraError, AuthError, AqaraClient, version_key
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class FP2Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client: AqaraClient):
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=timedelta(minutes=10))
        self.client = client
        self.install_lock = asyncio.Lock()
        self.pending_until = 0.0

    @property
    def busy(self):
        return time.monotonic() < self.pending_until or bool(self.data and self.data.status in (1, 4))

    async def _async_update_data(self):
        try:
            data = await self.client.snapshot()
        except AuthError as exc:
            raise ConfigEntryAuthFailed(str(exc)) from exc
        except AqaraError as exc:
            raise UpdateFailed(str(exc)) from exc
        # The API may report an old terminal status immediately after submission.
        # Keep a short guard even when status is not yet active.
        self.update_interval = timedelta(seconds=30) if (
            time.monotonic() < self.pending_until or data.status in (1, 4)
        ) else timedelta(minutes=10)
        return data

    async def install_latest(self, version, backup):
        async with self.install_lock:
            if backup:
                raise HomeAssistantError("Device firmware backup is not supported.")
            if self.busy:
                raise HomeAssistantError("An upgrade is already pending or in progress.")
            try:
                fresh = await self.client.snapshot()
                self.async_set_updated_data(fresh)
                if self.busy:
                    raise HomeAssistantError("An upgrade is already pending or in progress.")
                if not fresh.online:
                    raise HomeAssistantError("FP2 is offline in the Aqara cloud.")
                if version_key(fresh.latest) <= version_key(fresh.installed):
                    raise HomeAssistantError("No newer published firmware was found.")
                if version is not None and version != fresh.latest:
                    raise HomeAssistantError("Only the manufacturer's latest eligible firmware can be requested.")
                # In ambiguous network errors, do not automatically retry the write.
                self.pending_until = time.monotonic() + 180
                self.update_interval = timedelta(seconds=30)
                self.async_set_updated_data(fresh)
                await self.client.upgrade()
            except AqaraError as exc:
                raise HomeAssistantError(str(exc)) from exc
            finally:
                await self.async_request_refresh()
