"""Dahua All-in-One: local control of Dahua / Imou / Lechange cameras."""

from __future__ import annotations

import json
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .connection import DahuaConnection
from .coordinator import DahuaCoordinator
from .const import (
    CONF_HTTP_PORT,
    CONF_RTSP_PORT,
    CONF_TRANSPORT,
    DEFAULT_HTTP_PORT,
    DEFAULT_PORT,
    DEFAULT_RTSP_PORT,
    DOMAIN,
    SERVICE_PROBE,
    SERVICE_RPC,
    TRANSPORT_NETSDK,
)
from .probe import async_probe

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.CAMERA,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type DahuaConfigEntry = ConfigEntry[DahuaCoordinator]


def credentials_from_onvif(hass: HomeAssistant, entry_id: str) -> dict[str, Any]:
    """Read host/user/password from an existing ONVIF config entry."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != "onvif":
        raise ServiceValidationError(f"{entry_id} is not an ONVIF config entry")
    return {
        CONF_HOST: entry.data[CONF_HOST],
        CONF_USERNAME: entry.data[CONF_USERNAME],
        CONF_PASSWORD: entry.data[CONF_PASSWORD],
    }


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register domain services."""

    async def _probe(call: ServiceCall) -> ServiceResponse:
        data = dict(call.data)
        if entry_id := data.get("onvif_entry_id"):
            creds = credentials_from_onvif(hass, entry_id)
        elif entry_id := data.get("entry_id"):
            entry = hass.config_entries.async_get_entry(entry_id)
            if entry is None or entry.domain != DOMAIN:
                raise ServiceValidationError("Unknown dahua_aio entry")
            creds = dict(entry.data)
        else:
            creds = data
        if not creds.get(CONF_HOST):
            raise ServiceValidationError("Give onvif_entry_id, entry_id, or host/username/password")
        report = await async_probe(
            async_get_clientsession(hass),
            creds[CONF_HOST],
            creds.get(CONF_USERNAME, "admin"),
            creds.get(CONF_PASSWORD, ""),
            full=data.get("full", True),
        )
        return _jsonable(report)

    hass.services.async_register(
        DOMAIN,
        SERVICE_PROBE,
        _probe,
        schema=vol.Schema(
            {
                vol.Optional("onvif_entry_id"): cv.string,
                vol.Optional("entry_id"): cv.string,
                vol.Optional(CONF_HOST): cv.string,
                vol.Optional(CONF_USERNAME): cv.string,
                vol.Optional(CONF_PASSWORD): cv.string,
                vol.Optional("full", default=True): cv.boolean,
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )

    async def _rpc(call: ServiceCall) -> ServiceResponse:
        entry = hass.config_entries.async_get_entry(call.data["entry_id"])
        if entry is None or entry.domain != DOMAIN or not hasattr(entry, "runtime_data"):
            raise ServiceValidationError("Unknown or not loaded dahua_aio entry")
        conn: DahuaConnection = entry.runtime_data.conn
        obj = call.data.get("object")
        try:
            async with conn.lock:
                object_id: int | None = None
                if isinstance(obj, str) and obj and not obj.isdigit():
                    object_id = await conn.instance(obj, call.data.get("instance_params"))
                elif obj not in (None, ""):
                    object_id = int(obj)
                resp = await conn.rpc(
                    call.data["method"], call.data.get("params"), object_id=object_id
                )
        except Exception as err:
            raise HomeAssistantError(f"RPC failed: {err!r}") from err
        return _jsonable({"response": resp, "object_id": object_id})

    hass.services.async_register(
        DOMAIN,
        SERVICE_RPC,
        _rpc,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("method"): cv.string,
                vol.Optional("params"): vol.Any(dict, list, str, int, float, bool, None),
                vol.Optional("object"): vol.Any(str, int),
                vol.Optional("instance_params"): vol.Any(dict, None),
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DahuaConfigEntry) -> bool:
    """Set up one camera."""
    data = entry.data
    conn = DahuaConnection(
        hass,
        data[CONF_HOST],
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        data.get(CONF_TRANSPORT, TRANSPORT_NETSDK),
        data.get(CONF_PORT, DEFAULT_PORT),
        data.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT),
        data.get(CONF_RTSP_PORT, DEFAULT_RTSP_PORT),
    )
    try:
        await conn.connect()
    except Exception as err:
        await conn.close()
        raise ConfigEntryNotReady(f"Cannot connect to {data[CONF_HOST]}: {err}") from err
    coordinator = DahuaCoordinator(hass, entry, conn)
    try:
        await coordinator.async_discover()
    except Exception as err:
        await conn.close()
        raise ConfigEntryNotReady(f"Discovery failed on {data[CONF_HOST]}: {err}") from err
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DahuaConfigEntry) -> bool:
    """Unload."""
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_shutdown()
    return ok
