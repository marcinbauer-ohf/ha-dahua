"""Text: name field used by the Save preset / Delete preset buttons."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import DahuaCoordinator
from .entity import DahuaEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    if coord.meta.has_ptz:
        async_add_entities([DahuaPresetNameText(coord)])


class DahuaPresetNameText(DahuaEntity, TextEntity, RestoreEntity):
    _attr_icon = "mdi:form-textbox"
    _attr_native_max = 32

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "preset_name")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if not self.coordinator.preset_name_draft and (last := await self.async_get_last_state()):
            if last.state not in ("unknown", "unavailable"):
                self.coordinator.preset_name_draft = last.state

    @property
    def native_value(self) -> str:
        return self.coordinator.preset_name_draft

    async def async_set_value(self, value: str) -> None:
        self.coordinator.preset_name_draft = value
        self.async_write_ha_state()
