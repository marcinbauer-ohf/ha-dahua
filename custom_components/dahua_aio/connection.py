"""Transport-neutral connection: one `rpc()` whether the device speaks NetSDK or HTTP."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api.client import DahuaH5AClient
from .api.exceptions import DahuaH5AError, DahuaRpcError
from .api.http_rpc import DahuaHttpRpcClient
from .const import TRANSPORT_HTTP, TRANSPORT_NETSDK

_LOGGER = logging.getLogger(__name__)


class DahuaConnection:
    """Holds the live transport for one device."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        username: str,
        password: str,
        transport: str,
        port: int,
        http_port: int,
        rtsp_port: int,
    ) -> None:
        self.hass = hass
        self.host = host
        self.username = username
        self.password = password
        self.transport = transport
        self.rtsp_port = rtsp_port
        self.netsdk: DahuaH5AClient | None = None
        self.http: DahuaHttpRpcClient | None = None
        if transport == TRANSPORT_NETSDK:
            self.netsdk = DahuaH5AClient(
                host, username, password, port=port, rtsp_port=rtsp_port
            )
        else:
            self.http = DahuaHttpRpcClient(
                async_get_clientsession(hass), host, username, password, port=http_port
            )
        self.lock = asyncio.Lock()
        self._objects: dict[str, int] = {}
        # Awaited after every (re)connect, e.g. to re-attach the event stream.
        self.on_connect: list[Callable[[], Any]] = []
        self.connect_count = 0

    @property
    def connected(self) -> bool:
        if self.netsdk is not None:
            return self.netsdk.protocol.is_connected
        return self.http is not None and self.http.is_connected

    async def connect(self) -> None:
        self._objects.clear()
        self.connect_count += 1
        _LOGGER.debug("Connecting to %s (#%s)", self.host, self.connect_count)
        if self.netsdk is not None:
            await self.netsdk.connect()
        elif self.http is not None:
            await self.http.connect()
        for hook in list(self.on_connect):
            try:
                await hook()
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("on_connect hook failed for %s: %s", self.host, err)

    async def close(self) -> None:
        self._objects.clear()
        if self.netsdk is not None:
            await self.netsdk.close()
        elif self.http is not None:
            await self.http.close()

    def register_event_callback(self, cb: Callable[[Any], Any]) -> Callable[[], None]:
        if self.netsdk is not None:
            return self.netsdk.register_event_callback(cb)
        return lambda: None

    async def rpc(
        self,
        method: str,
        params: Any = None,
        *,
        object_id: int | None = None,
        raise_on_error: bool = False,
    ) -> dict[str, Any]:
        if not self.connected:
            await self.connect()
        client = self.netsdk or self.http
        assert client is not None
        try:
            return await client.rpc(
                method, params, object_id=object_id, raise_on_error=raise_on_error
            )
        except DahuaRpcError:
            raise
        except DahuaH5AError:
            # Dropped socket / stale session: reconnect once and retry.
            await self.close()
            await self.connect()
            return await client.rpc(
                method, params, object_id=object_id, raise_on_error=raise_on_error
            )

    async def instance(self, component: str, params: Any = None) -> int:
        """Return (cached) object id from `<component>.factory.instance`."""
        if component in self._objects:
            return self._objects[component]
        resp = await self.rpc(
            f"{component}.factory.instance",
            params if params is not None else {"channel": 0},
            raise_on_error=True,
        )
        obj = int(resp.get("result") or 0)
        if not obj:
            raise DahuaRpcError(f"{component}.factory.instance", "no object", resp)
        self._objects[component] = obj
        return obj

    def rtsp_url(self, subtype: int = 0) -> str:
        from urllib.parse import quote

        return (
            f"rtsp://{quote(self.username, safe='')}:{quote(self.password, safe='')}"
            f"@{self.host}:{self.rtsp_port}/cam/realmonitor?channel=1&subtype={subtype}"
        )
