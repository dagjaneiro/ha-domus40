"""Switch platform for EFAPEL Domus40 on/off switches and plugs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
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
    """Set up Domus40 switch entities."""
    coordinator = entry.runtime_data
    if coordinator.data is None:
        return

    async_add_entities(
        Domus40Switch(coordinator, device)
        for device in coordinator.data.switches.values()
    )


class Domus40Switch(Domus40DeviceEntity, SwitchEntity):
    """Representation of an EFAPEL Domus40 switch or smart plug."""

    def __init__(
        self,
        coordinator: Domus40Coordinator,
        device: Domus40Device,
    ) -> None:
        super().__init__(coordinator, device, collection="switches")
        if "plug" in device.device_type.lower():
            self._attr_device_class = SwitchDeviceClass.OUTLET
        else:
            self._attr_device_class = SwitchDeviceClass.SWITCH

    @property
    def is_on(self) -> bool | None:
        """Return True if the switch is on."""
        device = self._device
        if device is None:
            return None
        return device.switched_on or device.raw_level > 0

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        device = self._device
        if device is None:
            return
        await self.coordinator.async_set_device_level(
            device.device_id, 100, optimistic_collection="switches"
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        device = self._device
        if device is None:
            return
        await self.coordinator.async_set_device_level(
            device.device_id, 0, optimistic_collection="switches"
        )
