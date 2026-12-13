"""Switches generated from the feature map."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DahuaCoordinator, get_path
from .entity import DahuaEntity
from .features import SWITCHES, TableFeature


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    tables = coord.data.get("tables", {})
    ents = []
    for f in SWITCHES:
        if (res := f.resolve(tables)) is not None:
            ents.append(DahuaTableSwitch(coord, f, *res))
    keys = {e.feature.key for e in ents}
    if "privacy_mode" not in keys and "Encode" in tables:
        ents.append(DahuaVideoPrivacySwitch(coord))
    async_add_entities(ents)


class DahuaTableSwitch(DahuaEntity, SwitchEntity):
    def __init__(self, coord: DahuaCoordinator, feature: TableFeature, table: str, path: tuple) -> None:
        super().__init__(coord, feature.key)
        self.feature = feature
        self.table = table
        self.path = path
        self._attr_icon = feature.icon
        self._attr_entity_category = feature.category

    @property
    def is_on(self) -> bool | None:
        try:
            value = bool(get_path(self.tables[self.table], self.path))
        except (KeyError, IndexError, TypeError):
            return None
        return not value if self.feature.invert else value

    async def _write(self, on: bool) -> None:
        value = (not on) if self.feature.invert else on
        writes: list[tuple[tuple, Any]] = [(self.path, value)]
        tbl = self.tables.get(self.table)
        for p in self.feature.mirror_paths:
            try:
                get_path(tbl, p)
                writes.append((p, value))
            except (KeyError, IndexError, TypeError):
                pass
        if on:
            writes.extend(self.feature.on_extras)
        await self.coordinator.async_set_table_paths(self.table, writes)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(False)


class DahuaVideoPrivacySwitch(DahuaEntity, SwitchEntity):
    """Privacy for models without a lens mask: stop encoding video on every stream."""

    _attr_icon = "mdi:eye-off"

    def __init__(self, coord: DahuaCoordinator) -> None:
        super().__init__(coord, "privacy_mode")

    def _streams(self) -> list[tuple]:
        enc = self.tables.get("Encode")
        paths = []
        for fmt in ("MainFormat", "ExtraFormat"):
            try:
                for i, s in enumerate(get_path(enc, (0, fmt))):
                    if isinstance(s, dict) and "VideoEnable" in s:
                        paths.append((0, fmt, i, "VideoEnable"))
            except (KeyError, IndexError, TypeError):
                pass
        return paths

    @property
    def is_on(self) -> bool | None:
        try:
            return not bool(get_path(self.tables["Encode"], (0, "MainFormat", 0, "VideoEnable")))
        except (KeyError, IndexError, TypeError):
            return None

    async def _write(self, privacy: bool) -> None:
        await self.coordinator.async_set_table_paths("Encode", [(p, not privacy) for p in self._streams()])

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(False)
