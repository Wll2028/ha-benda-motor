"""奔达摩托车辆位置（device_tracker）。"""

from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, BendaCoordinator


class BendaTracker(CoordinatorEntity[BendaCoordinator], TrackerEntity):
    _attr_has_entity_name = True
    _attr_name = "车辆位置"
    _attr_source_type = SourceType.GPS
    _attr_icon = "mdi:motorbike"

    def __init__(self, coordinator: BendaCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.vin}_location"
        self._attr_device_info = coordinator.device_info

    @property
    def latitude(self):
        return self.coordinator.state.get("latitude")

    @property
    def longitude(self):
        return self.coordinator.state.get("longitude")

    @property
    def extra_state_attributes(self):
        state = self.coordinator.state
        attrs = {}
        for key in ("gps_time", "car_status", "oil_percentage"):
            if state.get(key) is not None:
                attrs[key] = state[key]
        return attrs


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BendaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([BendaTracker(coordinator)])
