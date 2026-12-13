"""Selects: table-backed modes plus PTZ preset."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DahuaCoordinator, get_path
from .entity import DahuaEntity
from .features import SELECTS, TableFeature


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    tables = coord.data.get("tables", {})
    ents: list[SelectEntity] = [
        DahuaTableSelect(coord, f, *res) for f in SELECTS if (res := f.resolve(tables)) is not None
    ]
    if coord.meta.has_ptz:
        ents.append(DahuaPresetSelect(coord))
    async_add_entities(ents)


class DahuaTableSelect(DahuaEntity, SelectEntity):
    def __init__(self, coord: DahuaCoordinator, feature: TableFeature, table: str, path: tuple) -> None:
        super().__init__(coord, feature.key)
        self.table = table
        self.path = path
        self._base_options = list(feature.options)
        self._attr_icon = feature.icon
        self._attr_entity_category = feature.category

    @property
    def current_option(self) -> str | None:
        try:
            return str(get_path(self.tables[self.table], self.path))
        except (KeyError, IndexError, TypeError):
            return None

    @property
    def options(self) -> list[str]:
        opts = list(self._base_options)
        cur = self.current_option
        if cur is not None and cur not in opts:
            opts.append(cur)
        return opts

    async def async_select_option(self, option: str) -> None:
        tbl = self.tables.get(self.table)
        writes = [(self.path, option)]
        # Lighting-style tables hold one entry per profile (day/night/normal): set all.
        if len(self.path) >= 3 and isinstance(self.path[1], int):
            try:
                profiles = get_path(tbl, self.path[:2][:1])
                for i in range(len(profiles)):
                    p = (self.path[0], i, *self.path[2:])
                    if p != self.path:
                        get_path(tbl, p)
                        writes.append((p, option))
            except (KeyError, IndexError, TypeError):
                pass
        await self.coordinator.async_set_table_paths(self.table, writes)


class DahuaPresetSelect(DahuaEntity, SelectEntity):
    _attr_icon = "mdi:map-marker-radius"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "ptz_preset")

    def _label(self, index: int) -> str:
        name = str(self.coordinator.presets.get(index, {}).get("name") or "").strip()
        return f"{index}: {name}" if name else str(index)

    @property
    def options(self) -> list[str]:
        return [self._label(i) for i in sorted(self.coordinator.presets)] or ["none"]

    @property
    def current_option(self) -> str | None:
        cur = self.coordinator.current_preset
        return self._label(cur) if cur in self.coordinator.presets else None

    @property
    def extra_state_attributes(self) -> dict:
        return {"presets": {str(k): v for k, v in self.coordinator.presets.items()}, "mode": self.coordinator.meta.preset_mode}

    async def async_select_option(self, option: str) -> None:
        for index in self.coordinator.presets:
            if self._label(index) == option:
                await self.coordinator.async_goto_preset(index)
                return
