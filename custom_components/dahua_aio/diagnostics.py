"""Diagnostics."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry) -> dict[str, Any]:
    coord = entry.runtime_data
    meta = asdict(coord.meta)
    meta["members"] = sorted(meta["members"])
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_PASSWORD, CONF_USERNAME}),
        "meta": meta,
        "data": coord.data,
        "last_event": coord.last_event,
        "connect_count": coord.conn.connect_count,
        "session_id": coord.conn.netsdk.protocol.session_id if coord.conn.netsdk else None,
    }
