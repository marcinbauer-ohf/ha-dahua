"""Sensors: storage, PTZ position, last event."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DahuaCoordinator
from .entity import DahuaEntity


def _disk(data: dict) -> dict:
    info = data.get("storage") or []
    if not info or not isinstance(info[0], dict):
        return {}
    dev = info[0]
    det = (dev.get("Detail") or [{}])[0] or {}
    return {"state": dev.get("State"), **det}


def _gb(v: Any) -> float | None:
    try:
        return round(float(v) / 1e9, 2)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, kw_only=True)
class DahuaSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict], Any]
    needs: str


SENSORS: tuple[DahuaSensorDescription, ...] = (
    DahuaSensorDescription(key="storage_state", needs="storage", icon="mdi:sd", entity_category=EntityCategory.DIAGNOSTIC,
                           value_fn=lambda d: _disk(d).get("state") or ("None" if not d.get("storage") else None)),
    DahuaSensorDescription(key="storage_total", needs="storage", native_unit_of_measurement=UnitOfInformation.GIGABYTES,
                           device_class=SensorDeviceClass.DATA_SIZE, entity_category=EntityCategory.DIAGNOSTIC,
                           value_fn=lambda d: _gb(_disk(d).get("TotalBytes"))),
    DahuaSensorDescription(key="storage_used", needs="storage", native_unit_of_measurement=PERCENTAGE,
                           state_class=SensorStateClass.MEASUREMENT, icon="mdi:sd", entity_category=EntityCategory.DIAGNOSTIC,
                           value_fn=lambda d: round(100 * float(_disk(d)["UsedBytes"]) / float(_disk(d)["TotalBytes"]), 1)
                           if _disk(d).get("TotalBytes") else None),
    DahuaSensorDescription(key="ptz_pan", needs="ptz", icon="mdi:pan-horizontal", entity_category=EntityCategory.DIAGNOSTIC,
                           state_class=SensorStateClass.MEASUREMENT,
                           value_fn=lambda d: ((d.get("ptz") or {}).get("Postion") or (d.get("ptz") or {}).get("Position") or [None])[0]),
    DahuaSensorDescription(key="ptz_tilt", needs="ptz", icon="mdi:pan-vertical", entity_category=EntityCategory.DIAGNOSTIC,
                           state_class=SensorStateClass.MEASUREMENT,
                           value_fn=lambda d: ((d.get("ptz") or {}).get("Postion") or (d.get("ptz") or {}).get("Position") or [None, None])[1]),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    m = coord.meta
    have = {"storage": m.has_storage, "ptz": m.has_ptz}
    ents: list[SensorEntity] = [DahuaSensor(coord, d) for d in SENSORS if have.get(d.needs)]
    ents.append(DahuaLastEventSensor(coord))
    async_add_entities(ents)


class DahuaSensor(DahuaEntity, SensorEntity):
    entity_description: DahuaSensorDescription

    def __init__(self, coord: DahuaCoordinator, desc: DahuaSensorDescription) -> None:
        super().__init__(coord, desc.key)
        self.entity_description = desc

    @property
    def native_value(self) -> Any:
        try:
            return self.entity_description.value_fn(self.coordinator.data or {})
        except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
            return None


class DahuaLastEventSensor(DahuaEntity, SensorEntity):
    _attr_icon = "mdi:bell-ring"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "last_event")

    @property
    def native_value(self) -> str | None:
        ev = self.coordinator.last_event
        return f"{ev['code']} {ev['action']}"[:255] if ev else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        ev = self.coordinator.last_event
        return {"code": ev["code"], "action": ev["action"], "data": ev["data"]} if ev else None
