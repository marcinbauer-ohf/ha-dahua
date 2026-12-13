"""Binary sensors driven by pushed events."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DahuaCoordinator
from .entity import DahuaEntity

EVENT_SENSORS: tuple[tuple[str, tuple[str, ...], BinarySensorDeviceClass | None, str | None], ...] = (
    ("motion", ("VideoMotion", "VideoMotionInfo", "MotionDetect"), BinarySensorDeviceClass.MOTION, None),
    ("human", ("SmartMotionHuman", "HumanDetect", "CrossLineDetection", "CrossRegionDetection"), BinarySensorDeviceClass.OCCUPANCY, "mdi:human"),
    ("animal", ("SmartMotionAnimal",), BinarySensorDeviceClass.MOTION, "mdi:paw"),
    ("sound", ("AudioMutation", "AudioAnomaly", "BabyCry"), BinarySensorDeviceClass.SOUND, None),
    ("tamper", ("VideoBlind", "VideoAbnormalDetection", "SceneChange"), BinarySensorDeviceClass.TAMPER, None),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    async_add_entities(DahuaEventBinarySensor(coord, *spec) for spec in EVENT_SENSORS)


class DahuaEventBinarySensor(DahuaEntity, BinarySensorEntity):
    def __init__(self, coord, key, codes, device_class, icon) -> None:
        super().__init__(coord, key)
        self._codes = codes
        self._attr_device_class = device_class
        if icon:
            self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return self.coordinator.event_active(self._codes)
