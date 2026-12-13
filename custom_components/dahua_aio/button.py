"""Buttons: PTZ nudges, calibration, reboot, siren."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DahuaCoordinator
from .entity import DahuaEntity

PTZ_BUTTONS = (
    ("up", "mdi:arrow-up-bold"),
    ("down", "mdi:arrow-down-bold"),
    ("left", "mdi:arrow-left-bold"),
    ("right", "mdi:arrow-right-bold"),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    ents: list[ButtonEntity] = [DahuaRebootButton(coord)]
    if coord.meta.has_ptz:
        ents += [DahuaPtzButton(coord, d, icon) for d, icon in PTZ_BUTTONS]
        # Only firmwares that list ptz.restartPtz can self-calibrate; Imou
        # models accept any ptz.start code but none of them calibrate.
        if "ptz.restartPtz" in coord.meta.methods.get("ptz", []):
            ents.append(DahuaCalibrateButton(coord))
    if coord.meta.has_coaxial or coord.meta.has_speak:
        ents.append(DahuaSirenButton(coord))
    async_add_entities(ents)


class DahuaPtzButton(DahuaEntity, ButtonEntity):
    def __init__(self, coord: DahuaCoordinator, direction: str, icon: str) -> None:
        super().__init__(coord, f"ptz_{direction}")
        self._direction = direction
        self._attr_icon = icon

    async def async_press(self) -> None:
        await self.coordinator.async_ptz_move(self._direction, 5, 0.4)


class DahuaCalibrateButton(DahuaEntity, ButtonEntity):
    _attr_icon = "mdi:compass-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "ptz_calibrate")

    async def async_press(self) -> None:
        await self.coordinator.async_call("ptz.restartPtz", None, component="ptz")


class DahuaRebootButton(DahuaEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:restart"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "reboot")

    async def async_press(self) -> None:
        await self.coordinator.async_call("magicBox.reboot")


class DahuaSirenButton(DahuaEntity, ButtonEntity):
    _attr_icon = "mdi:bullhorn"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "siren")

    async def async_press(self) -> None:
        c = self.coordinator
        if c.meta.has_coaxial:
            await c.async_call(
                "CoaxialControlIO.control",
                {"channel": 0, "info": [{"Type": 1, "IO": 1, "TriggerMode": 2}]},
            )
            return
        sound = (c.data or {}).get("tables", {}).get("Sound") or {}
        path = sound.get("AlarmSound", "/usr/data/audiofiles/siren/alarm.wav") if isinstance(sound, dict) else None
        await c.async_call("speak.startPlay", {"path": path, "Speaker": True}, component="speak")
