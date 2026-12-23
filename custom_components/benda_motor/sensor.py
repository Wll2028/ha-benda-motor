"""奔达摩托车况传感器实体。"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricPotential,
    UnitOfLength,
    UnitOfTemperature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, BendaCoordinator


@dataclass(frozen=True, kw_only=True)
class BendaSensorDescription(SensorEntityDescription):
    value_key: str = ""


def _desc(key: str, name: str, **kwargs) -> BendaSensorDescription:
    return BendaSensorDescription(key=key, value_key=key, name=name, **kwargs)


SENSORS: tuple[BendaSensorDescription, ...] = (
    _desc("oil_percentage", "油量", native_unit_of_measurement=PERCENTAGE,
          icon="mdi:fuel-percent", state_class=SensorStateClass.MEASUREMENT),
    _desc("total_mileage", "总里程", native_unit_of_measurement=UnitOfLength.KILOMETERS,
          device_class=SensorDeviceClass.DISTANCE, state_class=SensorStateClass.TOTAL_INCREASING),
    _desc("video_mileage", "仪表里程", native_unit_of_measurement=UnitOfLength.KILOMETERS,
          device_class=SensorDeviceClass.DISTANCE, state_class=SensorStateClass.TOTAL_INCREASING),
    _desc("battery_voltage", "蓄电池电压", native_unit_of_measurement=UnitOfElectricPotential.VOLT,
          device_class=SensorDeviceClass.VOLTAGE, state_class=SensorStateClass.MEASUREMENT),
    _desc("avg_fuel_consumption", "平均油耗", native_unit_of_measurement="L/100km",
          icon="mdi:fuel", state_class=SensorStateClass.MEASUREMENT),
    _desc("engine_temp", "发动机水温", native_unit_of_measurement=UnitOfTemperature.CELSIUS,
          device_class=SensorDeviceClass.TEMPERATURE, state_class=SensorStateClass.MEASUREMENT),
    _desc("speed", "车速", native_unit_of_measurement="km/h",
          device_class=SensorDeviceClass.SPEED, state_class=SensorStateClass.MEASUREMENT),
    _desc("gear", "档位", icon="mdi:car-shift-pattern"),
    _desc("drive_mode", "驾驶模式", icon="mdi:steering"),
    _desc("car_status", "车辆状态", icon="mdi:motorbike-electric"),
    _desc("gps_time", "GPS 时间", icon="mdi:clock-outline"),
    _desc("online_time", "上下线时间", icon="mdi:clock-check-outline"),
    _desc("signal", "信号", icon="mdi:signal"),
    _desc("plate", "车牌", icon="mdi:license"),
    _desc("vin", "VIN", icon="mdi:identifier"),
)


class BendaSensor(CoordinatorEntity[BendaCoordinator], SensorEntity):
    """一个车况字段。"""

    _attr_has_entity_name = True
    entity_description: BendaSensorDescription

    def __init__(self, coordinator: BendaCoordinator, description: BendaSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.vin}_{description.key}"
        self._attr_device_info = coordinator.device_info

    @property
    def native_value(self):
        return self.coordinator.state.get(self.entity_description.value_key)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BendaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(BendaSensor(coordinator, d) for d in SENSORS)
