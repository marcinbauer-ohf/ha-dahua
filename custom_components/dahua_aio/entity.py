"""Base entity."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DahuaCoordinator


class DahuaEntity(CoordinatorEntity[DahuaCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: DahuaCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        meta = coordinator.meta
        uid = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{uid}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uid)},
            name=entry.data.get("device_name") or entry.title,
            manufacturer=meta.vendor or "Dahua",
            model=meta.device_type or None,
            sw_version=meta.sw_version or None,
            hw_version=meta.hw_version or None,
            serial_number=meta.serial or None,
            configuration_url=f"http://{entry.data[CONF_HOST]}",
        )

    @property
    def tables(self) -> dict:
        return (self.coordinator.data or {}).get("tables", {})
