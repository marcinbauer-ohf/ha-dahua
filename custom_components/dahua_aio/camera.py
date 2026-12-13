"""RTSP camera entities (main + sub) with PTZ entity services."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from haffmpeg.tools import IMAGE_JPEG, ImageFrame

from .const import (
    SERVICE_PTZ_GOTO_PRESET,
    SERVICE_PTZ_MOVE,
    SERVICE_PTZ_REMOVE_PRESET,
    SERVICE_PTZ_SET_PRESET,
)
from .coordinator import PTZ_CODES, DahuaCoordinator
from .entity import DahuaEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord: DahuaCoordinator = entry.runtime_data
    async_add_entities([DahuaCamera(coord, 0), DahuaCamera(coord, 1)])
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_PTZ_MOVE,
        {
            vol.Required("direction"): vol.In(list(PTZ_CODES)),
            vol.Optional("speed", default=4): vol.All(vol.Coerce(int), vol.Range(min=1, max=8)),
            vol.Optional("duration", default=0.5): vol.All(vol.Coerce(float), vol.Range(min=0.05, max=10)),
        },
        "async_ptz_move",
    )
    preset = vol.All(vol.Coerce(int), vol.Range(min=1, max=255))
    platform.async_register_entity_service(SERVICE_PTZ_GOTO_PRESET, {vol.Required("preset"): preset}, "async_goto_preset")
    platform.async_register_entity_service(
        SERVICE_PTZ_SET_PRESET, {vol.Required("preset"): preset, vol.Optional("name", default=""): str}, "async_set_preset"
    )
    platform.async_register_entity_service(SERVICE_PTZ_REMOVE_PRESET, {vol.Required("preset"): preset}, "async_remove_preset")


class DahuaCamera(DahuaEntity, Camera):
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coord: DahuaCoordinator, subtype: int) -> None:
        DahuaEntity.__init__(self, coord, "main_stream" if subtype == 0 else "sub_stream")
        Camera.__init__(self)
        self._subtype = subtype
        self._attr_entity_registry_enabled_default = True

    @property
    def available(self) -> bool:
        return True

    async def stream_source(self) -> str | None:
        return self.coordinator.conn.rtsp_url(self._subtype)

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        ffmpeg = ImageFrame(get_ffmpeg_manager(self.hass).binary)
        return await ffmpeg.get_image(
            self.coordinator.conn.rtsp_url(self._subtype),
            output_format=IMAGE_JPEG,
            extra_cmd="-rtsp_transport tcp",
        )

    async def async_ptz_move(self, direction: str, speed: int = 4, duration: float = 0.5) -> None:
        await self.coordinator.async_ptz_move(direction, speed, duration)

    async def async_goto_preset(self, preset: int) -> None:
        await self.coordinator.async_goto_preset(preset)

    async def async_set_preset(self, preset: int, name: str = "") -> None:
        await self.coordinator.async_set_preset(preset, name or f"Preset {preset}")

    async def async_remove_preset(self, preset: int) -> None:
        await self.coordinator.async_remove_preset(preset)
