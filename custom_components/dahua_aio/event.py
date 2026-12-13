"""Event entity: one per camera, fires on every pushed alarm start."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DahuaCoordinator
from .entity import DahuaEntity

KNOWN = [
    "VideoMotion",
    "SmartMotionHuman",
    "SmartMotionAnimal",
    "AudioMutation",
    "AudioAnomaly",
    "VideoBlind",
    "CrossLineDetection",
    "CrossRegionDetection",
    "LeFunctionStatusSync",
    "other",
]


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    if coord.conn.netsdk is not None:
        async_add_entities([DahuaAlarmEvent(coord)])


class DahuaAlarmEvent(DahuaEntity, EventEntity):
    _attr_event_types = KNOWN
    _attr_icon = "mdi:alarm-light"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "alarm")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.coordinator.event_listeners.append(self._handle)
        self.async_on_remove(lambda: self.coordinator.event_listeners.remove(self._handle))

    @callback
    def _handle(self, payload: dict) -> None:
        if str(payload.get("action", "")).lower() not in ("start", "pulse"):
            return
        code = payload["code"] if payload["code"] in KNOWN else "other"
        self._trigger_event(code, {"code": payload["code"], "action": payload["action"], "data": payload.get("data")})
        self.async_write_ha_state()
