"""Dahua JSON-RPC over HTTP (/RPC2_Login + /RPC2) and CGI helpers.

Classic Dahua/Imou firmwares that still run a web server expose the same RPC methods
(magicBox.*, configManager.*, ptz.*, eventManager.*) over HTTP that port 37777 carries.
This client gives the integration a second transport with the same `rpc()` shape.
"""

from __future__ import annotations

import hashlib
import itertools
from typing import Any

import aiohttp

from .exceptions import DahuaAuthError, DahuaConnectionError, DahuaRpcError


def _md5u(value: str) -> str:
    return hashlib.md5(value.encode()).hexdigest().upper()


class DahuaHttpRpcClient:
    """Minimal async RPC2 client."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
        port: int = 80,
        timeout: float = 8.0,
    ) -> None:
        self._http = session
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._session_id: str | int | None = None
        self._ids = itertools.count(2)

    @property
    def base(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def is_connected(self) -> bool:
        return self._session_id is not None

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            async with self._http.post(
                f"{self.base}{path}", json=payload, timeout=self._timeout
            ) as resp:
                if resp.status != 200:
                    raise DahuaConnectionError(f"HTTP {resp.status} from {path}")
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise DahuaConnectionError(f"{path}: {err}") from err

    async def connect(self) -> str | int:
        first = await self._post(
            "/RPC2_Login",
            {
                "method": "global.login",
                "params": {
                    "userName": self.username,
                    "password": "",
                    "clientType": "Web3.0",
                    "loginType": "Direct",
                },
                "id": 1,
            },
        )
        params = first.get("params") or {}
        session = first.get("session")
        realm = params.get("realm")
        random = params.get("random")
        if not realm or random is None:
            raise DahuaConnectionError(f"Unexpected RPC2_Login challenge: {first}")
        if params.get("encryption") == "Basic":
            pwd = self.password
        else:
            pwd = _md5u(f"{self.username}:{random}:{_md5u(f'{self.username}:{realm}:{self.password}')}")
        second = await self._post(
            "/RPC2_Login",
            {
                "method": "global.login",
                "params": {
                    "userName": self.username,
                    "password": pwd,
                    "clientType": "Web3.0",
                    "loginType": "Direct",
                    "authorityType": params.get("encryption", "Default"),
                    "passwordType": params.get("encryption", "Default"),
                },
                "id": 2,
                "session": session,
            },
        )
        if not second.get("result"):
            raise DahuaAuthError(f"RPC2 login refused: {second.get('error')}")
        self._session_id = second.get("session", session)
        return self._session_id

    async def close(self) -> None:
        if self._session_id is not None:
            try:
                await self.rpc("global.logout")
            except Exception:  # noqa: BLE001
                pass
        self._session_id = None

    async def rpc(
        self,
        method: str,
        params: Any = None,
        *,
        object_id: int | None = None,
        raise_on_error: bool = False,
    ) -> dict[str, Any]:
        if self._session_id is None:
            await self.connect()
        payload: dict[str, Any] = {
            "method": method,
            "params": params,
            "id": next(self._ids),
            "session": self._session_id,
        }
        if object_id is not None:
            payload["object"] = object_id
        resp = await self._post("/RPC2", payload)
        err = resp.get("error") or {}
        if isinstance(err, dict) and err.get("code") in (287637505, 287637504):
            # Session expired / invalid: log in again once.
            self._session_id = None
            await self.connect()
            payload["session"] = self._session_id
            resp = await self._post("/RPC2", payload)
        if raise_on_error and not resp.get("result"):
            raise DahuaRpcError(method, resp.get("error"), resp)
        return resp
