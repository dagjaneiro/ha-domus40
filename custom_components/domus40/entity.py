"""Shared base entity for EFAPEL Domus40 devices."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Domus40Device
from .const import DOMAIN, MANUFACTURER
from .coordinator import Domus40Coordinator


class Domus40DeviceEntity(CoordinatorEntity[Domus40Coordinator]):
    """Base entity linked to a physical Domus40 actuator."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self,
        coordinator: Domus40Coordinator,
        device: Domus40Device,
        collection: str,
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device.device_id
        self._collection = collection
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{device.unique_key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.unique_key)},
            manufacturer=MANUFACTURER,
            model=device.hw_identifier or device.device_type or "Domus40 Actuator",
            name=device.name,
            sw_version=device.firmware_version,
            suggested_area=device.division_name,
            via_device=(DOMAIN, coordinator.hub_identifier),
        )

    @property
    def _device(self) -> Domus40Device | None:
        if self.coordinator.data is None:
            return None
        devices = getattr(self.coordinator.data, self._collection, None)
        if not isinstance(devices, dict):
            return None
        return devices.get(self._device_id)

    @property
    def available(self) -> bool:
        """Return True if coordinator has fresh data and the module is online."""
        device = self._device
        return super().available and device is not None and device.is_online

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return diagnostic attributes for the Domus40 module."""
        device = self._device
        if device is None:
            return {}
        attrs: dict[str, Any] = {
            "domus40_id": device.device_id,
            "domus40_type": device.device_type,
        }
        if device.hardware_address:
            attrs["hardware_address"] = device.hardware_address
        if device.division_name:
            attrs["division"] = device.division_name
        if device.regulator_state:
            attrs["regulator_state"] = device.regulator_state
        if device.is_protected:
            attrs["protected"] = True
        return attrs
