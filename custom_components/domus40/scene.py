"""Scene platform for EFAPEL Domus40 scenarios."""

from __future__ import annotations

from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import Domus40ConfigEntry
from .api import Domus40Scenario
from .const import DOMAIN
from .coordinator import Domus40Coordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Domus40ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Domus40 scenario scene entities."""
    coordinator = entry.runtime_data
    if coordinator.data is None:
        return

    async_add_entities(
        Domus40ScenarioScene(coordinator, scenario)
        for scenario in coordinator.data.scenarios.values()
    )


class Domus40ScenarioScene(CoordinatorEntity[Domus40Coordinator], Scene):
    """Representation of a Domus40 Home Server scenario."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: Domus40Coordinator,
        scenario: Domus40Scenario,
    ) -> None:
        super().__init__(coordinator)
        self._scenario_id = scenario.scenario_id
        self._attr_name = scenario.name
        self._attr_unique_id = (
            f"{coordinator.config_entry.entry_id}_scenario_{scenario.scenario_id}"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.hub_identifier)},
        )

    async def async_activate(self, **kwargs: Any) -> None:
        """Execute the Domus40 scenario."""
        await self.coordinator.async_execute_scenario(self._scenario_id)
