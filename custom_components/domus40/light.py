"""Light platform for EFAPEL Domus40 dimmers (LightingRegulator)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Domus40ConfigEntry
from .api import Domus40Device
from .coordinator import Domus40Coordinator
from .entity import Domus40DeviceEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Domus40ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Domus40 dimmable light entities."""
    coordinator = entry.runtime_data
    if coordinator.data is None:
        return

    async_add_entities(
        Domus40DimmerLight(coordinator, device)
        for device in coordinator.data.lights.values()
    )


class Domus40DimmerLight(Domus40DeviceEntity, LightEntity):
    """Representation of an EFAPEL Domus40 LightingRegulator dimmer."""

    def __init__(
        self,
        coordinator: Domus40Coordinator,
        device: Domus40Device,
    ) -> None:
        super().__init__(coordinator, device, collection="lights")
        if device.supports_level:
            self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
            self._attr_color_mode = ColorMode.BRIGHTNESS
        else:
            self._attr_supported_color_modes = {ColorMode.ONOFF}
            self._attr_color_mode = ColorMode.ONOFF

    @property
    def is_on(self) -> bool | None:
        """Return True if the light is on."""
        device = self._device
        if device is None:
            return None
        return device.switched_on or device.raw_level > 0

    @property
    def brightness(self) -> int | None:
        """Return brightness in Home Assistant 0..255 scale."""
        device = self._device
        if device is None or not device.supports_level:
            return None
        return round(device.raw_level * 255 / 100)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the light, optionally setting brightness."""
        device = self._device
        if device is None:
            return
        if ATTR_BRIGHTNESS in kwargs and device.supports_level:
            level = max(1, min(100, round(int(kwargs[ATTR_BRIGHTNESS]) * 100 / 255)))
        else:
            level = 100
        await self.coordinator.async_set_device_level(
            device.device_id, level, optimistic_collection="lights"
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the light."""
        device = self._device
        if device is None:
            return
        await self.coordinator.async_set_device_level(
            device.device_id, 0, optimistic_collection="lights"
        )
