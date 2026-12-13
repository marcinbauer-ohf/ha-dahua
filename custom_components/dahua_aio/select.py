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
    if coord.meta.has_presets:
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

    def _presets(self) -> list[dict]:
        return [p for p in (self.coordinator.data or {}).get("presets", []) if isinstance(p, dict)]

    def _label(self, p: dict) -> str:
        name = str(p.get("Name") or "").strip()
        return f"{p.get('Index')}: {name}" if name else str(p.get("Index"))

    @property
    def options(self) -> list[str]:
        return [self._label(p) for p in self._presets()] or ["none"]

    @property
    def current_option(self) -> str | None:
        st = (self.coordinator.data or {}).get("ptz") or {}
        pid = st.get("PresetID")
        for p in self._presets():
            if p.get("Index") == pid:
                return self._label(p)
        return None

    async def async_select_option(self, option: str) -> None:
        for p in self._presets():
            if self._label(p) == option:
                await self.coordinator.async_goto_preset(int(p["Index"]))
                return
