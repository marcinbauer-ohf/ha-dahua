"""Polling + push coordinator. Capability-driven: only tables the device has are read."""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, field
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api.exceptions import DahuaAuthError, DahuaH5AError, DahuaRpcError
from .connection import DahuaConnection
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

EVENT_HOLD_SECONDS = 10.0

# Every config table any entity can use. Only those in getMemberNames are polled.
WATCH_TABLES: tuple[str, ...] = (
    "General",
    "AELensMask",
    "LeLensMask",
    "MotionDetect",
    "SmartMotionDetect",
    "LeSmartTrack",
    "SmartTrack",
    "AudioDetect",
    "BlindDetect",
    "LightGlobal",
    "Lighting",
    "Lighting_V2",
    "VideoInDayNight",
    "VideoInOptions",
    "VideoImageControl",
    "AudioInputVolume",
    "AudioOutputVolume",
    "AudioInDenoise",
    "Encode",
    "Sound",
    "AlarmSound",
    "WhiteLight",
    "Record",
    "RecordMode",
    "PtzAutoMovement",
    "IntelliTrackScene",
)


def get_path(value: Any, path: tuple[Any, ...]) -> Any:
    """Walk dict keys / list indexes. Raise KeyError/IndexError/TypeError if absent."""
    for key in path:
        if isinstance(key, int):
            if not isinstance(value, list):
                raise TypeError(key)
            value = value[key]
        else:
            if not isinstance(value, dict):
                raise TypeError(key)
            value = value[key]
    return value


def has_path(value: Any, path: tuple[Any, ...]) -> bool:
    try:
        get_path(value, path)
    except (KeyError, IndexError, TypeError):
        return False
    return True


def set_path(value: Any, path: tuple[Any, ...], new: Any) -> None:
    parent = get_path(value, path[:-1])
    parent[path[-1]] = new


@dataclass
class DeviceMeta:
    device_type: str = ""
    serial: str = ""
    sw_version: str = ""
    hw_version: str = ""
    vendor: str = ""
    name: str = ""
    members: set[str] = field(default_factory=set)
    methods: dict[str, list[str]] = field(default_factory=dict)
    has_ptz: bool = False
    has_presets: bool = False
    has_storage: bool = False
    has_speak: bool = False
    has_coaxial: bool = False


class DahuaCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """One per camera."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, conn: DahuaConnection) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {entry.data[CONF_HOST]}",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
            config_entry=entry,
        )
        self.conn = conn
        self.meta = DeviceMeta()
        self.active_events: dict[str, float] = {}
        self.last_event: dict[str, Any] | None = None
        self.event_listeners: list[Any] = []
        self._events_attached = False
        self._unsub_events = conn.register_event_callback(self._on_event)

    # ------------------------------------------------------------------ setup
    async def async_discover(self) -> None:
        """Learn what the device has. Called once before the first refresh."""
        c = self.conn
        m = self.meta

        async def p(method: str, key: str) -> Any:
            try:
                return ((await c.rpc(method)).get("params") or {}).get(key)
            except DahuaH5AError:
                return None

        async with c.lock:
            m.device_type = str(await p("magicBox.getDeviceType", "type") or "")
            m.serial = str(await p("magicBox.getSerialNo", "sn") or "")
            sw = await p("magicBox.getSoftwareVersion", "version")
            m.sw_version = str(sw.get("Version", "")) if isinstance(sw, dict) else str(sw or "")
            m.hw_version = str(await p("magicBox.getHardwareVersion", "version") or "")
            m.vendor = str(await p("magicBox.getVendor", "vendor") or "")
            names = await p("configManager.getMemberNames", "names")
            m.members = {str(n) for n in names} if isinstance(names, list) else set()
            if not m.members:
                # Some firmwares do not implement getMemberNames: try each table.
                for t in WATCH_TABLES:
                    try:
                        r = await c.rpc("configManager.getConfig", {"name": t})
                    except DahuaH5AError:
                        continue
                    if r.get("result"):
                        m.members.add(t)
            for comp in ("ptz", "speak", "CoaxialControlIO", "storage", "eventManager"):
                lst = await p(f"{comp}.listMethod", "method")
                m.methods[comp] = [str(x) for x in lst] if isinstance(lst, list) else []
            try:
                obj = await c.instance("ptz")
                st = await c.rpc("ptz.getStatus", None, object_id=obj)
                m.has_ptz = bool(st.get("result")) or bool(m.methods.get("ptz"))
            except DahuaH5AError:
                m.has_ptz = bool(m.methods.get("ptz"))
            if m.has_ptz:
                try:
                    obj = await c.instance("ptz")
                    r = await c.rpc("ptz.getPresets", None, object_id=obj)
                    m.has_presets = bool(r.get("result"))
                except DahuaH5AError:
                    m.has_presets = False
            try:
                r = await c.rpc("storage.getDeviceAllInfo")
                m.has_storage = bool(r.get("result"))
            except DahuaH5AError:
                m.has_storage = False
            m.has_speak = bool(m.methods.get("speak"))
            m.has_coaxial = bool(m.methods.get("CoaxialControlIO"))
        general = None
        if "General" in m.members:
            try:
                general = (await c.rpc("configManager.getConfig", {"name": "General"})).get("params", {}).get("table")
            except DahuaH5AError:
                pass
        if isinstance(general, dict):
            m.name = str(general.get("MachineName", ""))
        _LOGGER.debug("Discovered %s: %s", self.conn.host, m)

    # ------------------------------------------------------------------ polling
    async def _ensure_events(self) -> None:
        if self._events_attached or self.conn.netsdk is None:
            return
        try:
            await self.conn.netsdk.attach_events()
            self._events_attached = True
        except DahuaH5AError as err:
            _LOGGER.debug("Event attach failed on %s: %s", self.conn.host, err)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            async with self.conn.lock:
                if not self.conn.connected:
                    self._events_attached = False
                    await self.conn.connect()
                await self._ensure_events()
                return await self._fetch()
        except DahuaAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except DahuaH5AError as err:
            self._events_attached = False
            try:
                await self.conn.close()
            except Exception:  # noqa: BLE001
                pass
            raise UpdateFailed(f"{self.conn.host}: {err}") from err

    async def _fetch(self) -> dict[str, Any]:
        c = self.conn
        data: dict[str, Any] = {"tables": {}, "errors": {}}
        for name in WATCH_TABLES:
            if name not in self.meta.members:
                continue
            r = await c.rpc("configManager.getConfig", {"name": name})
            if r.get("result"):
                data["tables"][name] = (r.get("params") or {}).get("table")
            else:
                data["errors"][name] = r.get("error")
        if self.meta.has_ptz:
            try:
                obj = await c.instance("ptz")
                r = await c.rpc("ptz.getStatus", None, object_id=obj)
                data["ptz"] = (r.get("params") or {}).get("status") or {}
                if self.meta.has_presets:
                    r = await c.rpc("ptz.getPresets", None, object_id=obj)
                    data["presets"] = (r.get("params") or {}).get("presets") or []
            except DahuaRpcError as err:
                data["errors"]["ptz"] = str(err)
        if self.meta.has_storage:
            r = await c.rpc("storage.getDeviceAllInfo")
            data["storage"] = (r.get("params") or {}).get("info") or []
        return data

    # ------------------------------------------------------------------ writes
    async def async_set_table_paths(
        self, table: str, writes: list[tuple[tuple[Any, ...], Any]]
    ) -> None:
        """Read-modify-write a config table."""
        async with self.conn.lock:
            r = await self.conn.rpc("configManager.getConfig", {"name": table}, raise_on_error=True)
            current = copy.deepcopy((r.get("params") or {}).get("table"))
            for path, value in writes:
                set_path(current, path, value)
            resp = await self.conn.rpc(
                "configManager.setConfig",
                {"name": table, "table": current, "options": []},
            )
            if not resp.get("result"):
                raise HomeAssistantError(f"Camera refused {table}: {resp.get('error')}")
        if self.data:
            self.data["tables"][table] = current
            self.async_update_listeners()
        await self.async_request_refresh()

    async def async_call(self, method: str, params: Any = None, component: str | None = None) -> dict[str, Any]:
        async with self.conn.lock:
            obj = await self.conn.instance(component) if component else None
            resp = await self.conn.rpc(method, params, object_id=obj)
        if not resp.get("result"):
            raise HomeAssistantError(f"{method} failed: {resp.get('error')}")
        return resp

    async def async_ptz_move(self, direction: str, speed: int = 4, duration: float = 0.5) -> None:
        code = PTZ_CODES[direction]
        spd = max(1, min(8, int(speed)))
        async with self.conn.lock:
            obj = await self.conn.instance("ptz")
            r = await self.conn.rpc(
                "ptz.start",
                {"code": code, "arg1": spd, "arg2": spd, "arg3": 0},
                object_id=obj,
            )
            if not r.get("result"):
                raise HomeAssistantError(f"ptz.start refused: {r.get('error')}")
        await asyncio.sleep(max(0.05, float(duration)))
        async with self.conn.lock:
            await self.conn.rpc(
                "ptz.stop",
                {"code": code, "arg1": 0, "arg2": 0, "arg3": 0},
                object_id=obj,
            )
        await self.async_request_refresh()

    async def async_goto_preset(self, index: int) -> None:
        async with self.conn.lock:
            obj = await self.conn.instance("ptz")
            r = await self.conn.rpc("ptz.gotoPreset", {"index": int(index)}, object_id=obj)
            if not r.get("result"):
                r = await self.conn.rpc(
                    "ptz.start",
                    {"code": "GotoPreset", "arg1": 0, "arg2": int(index), "arg3": 0},
                    object_id=obj,
                )
            if not r.get("result"):
                raise HomeAssistantError(f"Goto preset refused: {r.get('error')}")
        await self.async_request_refresh()

    async def async_set_preset(self, index: int, name: str) -> None:
        async with self.conn.lock:
            obj = await self.conn.instance("ptz")
            r = await self.conn.rpc("ptz.setPreset", {"index": int(index), "name": name}, object_id=obj)
            if not r.get("result"):
                r = await self.conn.rpc(
                    "ptz.start",
                    {"code": "SetPreset", "arg1": 0, "arg2": int(index), "arg3": 0},
                    object_id=obj,
                )
            if not r.get("result"):
                raise HomeAssistantError(f"Set preset refused: {r.get('error')}")
        await self.async_request_refresh()

    async def async_remove_preset(self, index: int) -> None:
        async with self.conn.lock:
            obj = await self.conn.instance("ptz")
            r = await self.conn.rpc("ptz.removePreset", {"index": int(index)}, object_id=obj)
            if not r.get("result"):
                r = await self.conn.rpc(
                    "ptz.start",
                    {"code": "ClearPreset", "arg1": 0, "arg2": int(index), "arg3": 0},
                    object_id=obj,
                )
            if not r.get("result"):
                raise HomeAssistantError(f"Remove preset refused: {r.get('error')}")
        await self.async_request_refresh()

    # ------------------------------------------------------------------ events
    @callback
    def _on_event(self, event: Any) -> None:
        code = str(getattr(event, "code", ""))
        action = str(getattr(event, "action", ""))
        payload = {
            "entry_id": self.config_entry.entry_id,
            "host": self.conn.host,
            "code": code,
            "action": action,
            "index": getattr(event, "index", 0),
            "data": getattr(event, "data", {}),
        }
        self.last_event = payload
        now = time.monotonic()
        if action.lower() in ("start", "pulse"):
            self.active_events[code] = now + (EVENT_HOLD_SECONDS if action.lower() == "pulse" else 3600)
            self.hass.loop.call_later(EVENT_HOLD_SECONDS + 0.5, self.async_update_listeners)
        elif action.lower() == "stop":
            self.active_events.pop(code, None)
        self.hass.bus.async_fire(f"{DOMAIN}_event", payload)
        for listener in list(self.event_listeners):
            listener(payload)
        self.async_update_listeners()

    def event_active(self, codes: tuple[str, ...]) -> bool:
        now = time.monotonic()
        return any(self.active_events.get(c, 0) > now for c in codes)

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        if self._unsub_events:
            self._unsub_events()
            self._unsub_events = None
        await self.conn.close()


PTZ_CODES: dict[str, str] = {
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "left_up": "LeftUp",
    "right_up": "RightUp",
    "left_down": "LeftDown",
    "right_down": "RightDown",
    "zoom_in": "ZoomTele",
    "zoom_out": "ZoomWide",
}
