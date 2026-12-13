"""Numbers generated from the feature map."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DahuaCoordinator, get_path
from .entity import DahuaEntity
from .features import NUMBERS, TableFeature


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    tables = coord.data.get("tables", {})
    async_add_entities(
        DahuaTableNumber(coord, f, *res) for f in NUMBERS if (res := f.resolve(tables)) is not None
    )


class DahuaTableNumber(DahuaEntity, NumberEntity):
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coord: DahuaCoordinator, feature: TableFeature, table: str, path: tuple) -> None:
        super().__init__(coord, feature.key)
        self.table = table
        self.path = path
        self._attr_icon = feature.icon
        self._attr_entity_category = feature.category
        self._attr_native_min_value = feature.min_value
        self._attr_native_max_value = feature.max_value
        self._attr_native_step = feature.step
        self._attr_native_unit_of_measurement = feature.unit

    @property
    def native_value(self) -> float | None:
        try:
            return float(get_path(self.tables[self.table], self.path))
        except (KeyError, IndexError, TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_table_paths(self.table, [(self.path, int(value))])
