"""Buttons: PTZ nudges, presets, calibration, reboot, siren."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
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
        ents += [DahuaSavePresetButton(coord), DahuaDeletePresetButton(coord)]
    if coord.meta.has_coaxial or coord.meta.has_speak:
        ents.append(DahuaSirenButton(coord))
    async_add_entities(ents)

    if not coord.meta.has_ptz:
        return

    # One "go to" button per saved preset, kept in step with the preset list.
    uid = entry.unique_id or entry.entry_id
    registry = er.async_get(hass)
    known: set[int] = set()

    @callback
    def _sync_presets() -> None:
        current = set(coord.presets)
        new = current - known
        if new:
            known.update(new)
            async_add_entities([DahuaGotoPresetButton(coord, i) for i in sorted(new)])
        for index in known - current:
            known.discard(index)
            if ent_id := registry.async_get_entity_id("button", "dahua_aio", f"{uid}_preset_{index}"):
                registry.async_remove(ent_id)

    # Drop leftovers from presets deleted while HA was down.
    for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
        if ent.domain == "button" and ent.unique_id.startswith(f"{uid}_preset_"):
            try:
                idx = int(ent.unique_id.rsplit("_", 1)[1])
            except ValueError:
                continue
            if idx not in coord.presets:
                registry.async_remove(ent.entity_id)

    _sync_presets()
    entry.async_on_unload(coord.async_add_listener(_sync_presets))


class DahuaGotoPresetButton(DahuaEntity, ButtonEntity):
    _attr_icon = "mdi:map-marker-radius"

    def __init__(self, coord: DahuaCoordinator, index: int) -> None:
        super().__init__(coord, f"preset_{index}")
        self._attr_translation_key = None
        self._index = index

    @property
    def name(self) -> str:
        label = str(self.coordinator.presets.get(self._index, {}).get("name") or "").strip()
        return f"Preset {label or self._index}"

    @property
    def available(self) -> bool:
        return super().available and self._index in self.coordinator.presets

    @property
    def extra_state_attributes(self) -> dict:
        return {"preset_index": self._index}

    async def async_press(self) -> None:
        await self.coordinator.async_goto_preset(self._index)


class DahuaSavePresetButton(DahuaEntity, ButtonEntity):
    _attr_icon = "mdi:content-save"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "preset_save")

    async def async_press(self) -> None:
        await self.coordinator.async_save_named_preset(self.coordinator.preset_name_draft)


class DahuaDeletePresetButton(DahuaEntity, ButtonEntity):
    _attr_icon = "mdi:delete"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "preset_delete")

    async def async_press(self) -> None:
        name = self.coordinator.preset_name_draft.strip()
        index = self.coordinator.preset_index_by_name(name) if name else None
        if index is None:
            raise HomeAssistantError(f"No preset named '{name}'" if name else "Type the preset name to delete")
        await self.coordinator.async_remove_preset(index)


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
