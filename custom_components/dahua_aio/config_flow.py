"""Config flow: import credentials from an ONVIF entry or type them in."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .api.exceptions import DahuaAuthError
from .connection import DahuaConnection
from .const import (
    CONF_HTTP_PORT,
    CONF_ONVIF_ENTRY,
    CONF_RTSP_PORT,
    CONF_TRANSPORT,
    DEFAULT_HTTP_PORT,
    DEFAULT_PORT,
    DEFAULT_RTSP_PORT,
    DEFAULT_USERNAME,
    DOMAIN,
    TRANSPORT_HTTP,
    TRANSPORT_NETSDK,
)

_LOGGER = logging.getLogger(__name__)


class DahuaAioConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle setup."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self.hass.config_entries.async_entries("onvif"):
            return self.async_show_menu(step_id="user", menu_options=["onvif", "manual"])
        return await self.async_step_manual()

    async def async_step_onvif(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entries = self.hass.config_entries.async_entries("onvif")
        if user_input is not None:
            src = self.hass.config_entries.async_get_entry(user_input[CONF_ONVIF_ENTRY])
            if src is not None:
                return await self._async_try(
                    {
                        CONF_HOST: src.data[CONF_HOST],
                        CONF_USERNAME: src.data[CONF_USERNAME],
                        CONF_PASSWORD: src.data[CONF_PASSWORD],
                        CONF_ONVIF_ENTRY: src.entry_id,
                        "device_name": src.data.get("name") or src.title.split(" - ")[0],
                    },
                    "onvif",
                )
            errors["base"] = "unknown"
        options = [SelectOptionDict(value=e.entry_id, label=e.title) for e in entries]
        return self.async_show_form(
            step_id="onvif",
            data_schema=vol.Schema(
                {vol.Required(CONF_ONVIF_ENTRY): SelectSelector(SelectSelectorConfig(options=options))}
            ),
            errors=errors,
        )

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return await self._async_try(dict(user_input), "manual")
        return self._manual_form({})

    def _manual_form(self, errors: dict[str, str], defaults: dict[str, Any] | None = None) -> ConfigFlowResult:
        d = defaults or {}
        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=d.get(CONF_HOST, "")): str,
                    vol.Required(CONF_USERNAME, default=d.get(CONF_USERNAME, DEFAULT_USERNAME)): str,
                    vol.Required(CONF_PASSWORD, default=d.get(CONF_PASSWORD, "")): str,
                }
            ),
            errors=errors,
        )

    async def _async_try(self, data: dict[str, Any], step: str) -> ConfigFlowResult:
        last_error = "cannot_connect"
        for transport in (TRANSPORT_NETSDK, TRANSPORT_HTTP):
            conn = DahuaConnection(
                self.hass,
                data[CONF_HOST],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                transport,
                DEFAULT_PORT,
                DEFAULT_HTTP_PORT,
                DEFAULT_RTSP_PORT,
            )
            try:
                await conn.connect()
                sn = ((await conn.rpc("magicBox.getSerialNo")).get("params") or {}).get("sn")
                dtype = ((await conn.rpc("magicBox.getDeviceType")).get("params") or {}).get("type")
            except DahuaAuthError as err:
                _LOGGER.debug("%s auth failed: %s", transport, err)
                last_error = "invalid_auth"
                continue
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("%s failed: %s", transport, err)
                continue
            finally:
                try:
                    await conn.close()
                except Exception:  # noqa: BLE001
                    pass
            _LOGGER.warning(
                "dahua_aio setup: %s answered serial=%r type=%r via %s",
                data[CONF_HOST], sn, dtype, transport,
            )
            uid = str(sn or data[CONF_HOST])
            clash = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, uid)
            if clash is not None and clash.data.get(CONF_HOST) != data[CONF_HOST]:
                # ponytail: serial already used by another host; fall back to
                # the ONVIF entry's unique id (its MAC) or the host so we never
                # repoint an existing camera at another device.
                src = self.hass.config_entries.async_get_entry(data.get(CONF_ONVIF_ENTRY) or "")
                uid = f"{uid}_{(src and src.unique_id) or data[CONF_HOST]}"
            await self.async_set_unique_id(uid)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"{dtype or 'Dahua'} ({data[CONF_HOST]})",
                data={
                    **data,
                    CONF_TRANSPORT: transport,
                    CONF_PORT: DEFAULT_PORT,
                    CONF_HTTP_PORT: DEFAULT_HTTP_PORT,
                    CONF_RTSP_PORT: DEFAULT_RTSP_PORT,
                },
            )
        if step == "onvif":
            return self.async_abort(reason=last_error)
        return self._manual_form({"base": last_error}, data)
