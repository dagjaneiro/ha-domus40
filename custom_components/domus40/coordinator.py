"""DataUpdateCoordinator for EFAPEL Domus40."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    Domus40AuthError,
    Domus40Client,
    Domus40Error,
    Domus40Snapshot,
)
from .const import (
    CONF_INVERT_DIRECTION,
    CONF_SCAN_INTERVAL,
    DEFAULT_INVERT_DIRECTION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

if TYPE_CHECKING:
    from . import Domus40ConfigEntry

_LOGGER = logging.getLogger(__name__)

CONFIRM_REFRESH_DELAY_SECONDS = 3.0


class Domus40Coordinator(DataUpdateCoordinator[Domus40Snapshot]):
    """Coordinate polling and optimistic updates for a Domus40 Home Server."""

    config_entry: Domus40ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: Domus40ConfigEntry,
        client: Domus40Client,
        host: str,
        port: int,
    ) -> None:
        scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{host}_{port}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self.host = host
        self.port = port
        self.hub_identifier = f"hub_{entry.entry_id}"
        self._confirm_tasks: dict[int, asyncio.Task[None]] = {}

    @property
    def invert_direction(self) -> bool:
        """Return whether blind 0%/100% open/close direction is inverted."""
        return bool(
            self.config_entry.options.get(
                CONF_INVERT_DIRECTION, DEFAULT_INVERT_DIRECTION
            )
        )

    async def _async_update_data(self) -> Domus40Snapshot:
        """Fetch latest state from the Domus40 Home Server."""
        try:
            return await self.client.async_fetch_snapshot()
        except Domus40AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Domus40Error as err:
            raise UpdateFailed(str(err)) from err

    async def async_set_device_level(
        self,
        device_id: int,
        raw_level: int,
        optimistic_collection: str = "blinds",
    ) -> None:
        """Send a level command, apply an optimistic update, and confirm shortly after."""
        clamped = max(0, min(100, int(raw_level)))
        await self.client.async_set_device_level(device_id, clamped)

        if self.data is not None:
            collection = getattr(self.data, optimistic_collection, None)
            if isinstance(collection, dict) and device_id in collection:
                dev = collection[device_id]
                dev.raw_level = clamped
                dev.switched_on = clamped > 0
                self.async_set_updated_data(self.data)

        self._schedule_confirmation_refresh(device_id)

    async def async_execute_scenario(self, scenario_id: int) -> None:
        """Execute a Domus40 scenario and confirm device states shortly after."""
        await self.client.async_execute_scenario(scenario_id)
        self._schedule_confirmation_refresh(-scenario_id)

    def _schedule_confirmation_refresh(self, key: int) -> None:
        existing = self._confirm_tasks.pop(key, None)
        if existing and not existing.done():
            existing.cancel()

        async def _confirm() -> None:
            try:
                await asyncio.sleep(CONFIRM_REFRESH_DELAY_SECONDS)
                await self.async_request_refresh()
            except asyncio.CancelledError:
                return
            finally:
                self._confirm_tasks.pop(key, None)

        self._confirm_tasks[key] = self.hass.async_create_task(_confirm())

    async def async_shutdown_tasks(self) -> None:
        """Cancel any pending confirmation refresh tasks."""
        for task in list(self._confirm_tasks.values()):
            if not task.done():
                task.cancel()
        self._confirm_tasks.clear()
