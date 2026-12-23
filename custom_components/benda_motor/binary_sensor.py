"""奔达摩托二进制传感器（在线、ACC、报警、轮胎异常）。"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, BendaCoordinator


@dataclass(frozen=True, kw_only=True)
class BendaBinaryDescription(BinarySensorEntityDescription):
    value_key: str = ""


def _desc(key: str, name: str, device_class=None, icon=None) -> BendaBinaryDescription:
    kwargs: dict = {"key": key, "value_key": key, "name": name}
    if device_class:
        kwargs["device_class"] = device_class
    if icon:
        kwargs["icon"] = icon
    return BendaBinaryDescription(**kwargs)


BINARIES: tuple[BendaBinaryDescription, ...] = (
    _desc("online", "车辆在线", BinarySensorDeviceClass.CONNECTIVITY),
    _desc("acc", "ACC 电源", icon="mdi:power"),
    _desc("alarm", "报警", BinarySensorDeviceClass.SAFETY),
    _desc("tire_abnormal", "轮胎异常", BinarySensorDeviceClass.PROBLEM),
)


class BendaBinarySensor(CoordinatorEntity[BendaCoordinator], BinarySensorEntity):
    _attr_has_entity_name = True
    entity_description: BendaBinaryDescription

    def __init__(self, coordinator: BendaCoordinator, description: BendaBinaryDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.vin}_{description.key}"
        self._attr_device_info = coordinator.device_info

    @property
    def is_on(self):
        value = self.coordinator.state.get(self.entity_description.value_key)
        if value is None:
            return None
        return bool(value)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BendaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(BendaBinarySensor(coordinator, d) for d in BINARIES)
