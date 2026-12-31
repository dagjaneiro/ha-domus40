"""Cover platform for EFAPEL Domus40 roller blinds."""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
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
    """Set up Domus40 blind cover entities."""
    coordinator = entry.runtime_data
    if coordinator.data is None:
        return

    async_add_entities(
        Domus40BlindCover(coordinator, device)
        for device in coordinator.data.blinds.values()
    )


class Domus40BlindCover(Domus40DeviceEntity, CoverEntity):
    """Representation of an EFAPEL Domus40 roller blind actuator."""

    _attr_device_class = CoverDeviceClass.BLIND

    def __init__(
        self,
        coordinator: Domus40Coordinator,
        device: Domus40Device,
    ) -> None:
        super().__init__(coordinator, device, collection="blinds")
        features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
        if device.supports_level:
            features |= CoverEntityFeature.SET_POSITION
        self._attr_supported_features = features

    @property
    def current_cover_position(self) -> int | None:
        """Return current position (0 = closed, 100 = open)."""
        device = self._device
        if device is None:
            return None
        return device.open_percent(self.coordinator.invert_direction)

    @property
    def is_closed(self) -> bool | None:
        """Return True if the blind is fully closed."""
        pos = self.current_cover_position
        if pos is None:
            return None
        return pos == 0

    @property
    def is_opening(self) -> bool | None:
        """Return True if the blind is currently opening."""
        device = self._device
        if device is None or not device.regulator_state:
            return None
        pos = self.current_cover_position
        if pos is not None and pos >= 100:
            return False
        state = device.regulator_state.lower()
        target = "goingdown" if self.coordinator.invert_direction else "goingup"
        return state == target

    @property
    def is_closing(self) -> bool | None:
        """Return True if the blind is currently closing."""
        device = self._device
        if device is None or not device.regulator_state:
            return None
        pos = self.current_cover_position
        if pos is not None and pos <= 0:
            return False
        state = device.regulator_state.lower()
        target = "goingup" if self.coordinator.invert_direction else "goingdown"
        return state == target

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the blind to 100%."""
        await self.async_set_cover_position(**{ATTR_POSITION: 100})

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the blind to 0%."""
        await self.async_set_cover_position(**{ATTR_POSITION: 0})

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move the blind to a specific opening percentage."""
        device = self._device
        if device is None:
            return
        target_open = int(kwargs[ATTR_POSITION])
        raw_level = device.raw_level_for_open_percent(
            target_open, self.coordinator.invert_direction
        )
        await self.coordinator.async_set_device_level(
            device.device_id, raw_level, optimistic_collection="blinds"
        )
