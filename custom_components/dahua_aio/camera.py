"""RTSP camera entities (main + sub stream)."""

from __future__ import annotations

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from haffmpeg.tools import IMAGE_JPEG, ImageFrame

from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    conn = entry.runtime_data
    async_add_entities(
        [DahuaCamera(entry, conn, 0, "Main"), DahuaCamera(entry, conn, 1, "Sub")]
    )


class DahuaCamera(Camera):
    _attr_has_entity_name = True
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, entry, conn, subtype: int, label: str) -> None:
        super().__init__()
        self._conn = conn
        self._subtype = subtype
        self._attr_name = label
        self._attr_unique_id = f"{entry.unique_id}_camera_{subtype}"
        self._attr_entity_registry_enabled_default = True
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name=entry.title,
            manufacturer="Dahua / Imou",
        )

    async def stream_source(self) -> str | None:
        return self._conn.rtsp_url(self._subtype)

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        ffmpeg = ImageFrame(get_ffmpeg_manager(self.hass).binary)
        return await ffmpeg.get_image(
            self._conn.rtsp_url(self._subtype),
            output_format=IMAGE_JPEG,
            extra_cmd="-rtsp_transport tcp",
        )
