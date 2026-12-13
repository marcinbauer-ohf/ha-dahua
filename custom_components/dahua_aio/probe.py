"""Capability probe: what does this Dahua/Imou device answer, and on which transport."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from .api.client import DahuaH5AClient
from .api.http_rpc import DahuaHttpRpcClient

PROBE_PORTS = (80, 443, 554, 5000, 8086, 37777, 37778, 34567)

COMPONENTS = (
    "magicBox",
    "configManager",
    "eventManager",
    "ptz",
    "storage",
    "devVideoInput",
    "coaxialControlIO",
    "speak",
    "alarm",
    "LeLensMask",
    "netApp",
    "Lechange",
    "LightGlobal",
    "system",
)


def _short(value: Any, limit: int = 4000) -> Any:
    text = json.dumps(value, default=str)
    if len(text) <= limit:
        return value
    return text[:limit] + "...(truncated)"


async def _port_open(host: str, port: int) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 3)
    except (OSError, TimeoutError):
        return False
    writer.close()
    try:
        await writer.wait_closed()
    except Exception:  # noqa: BLE001
        pass
    return True


async def _http_checks(
    session: aiohttp.ClientSession, host: str, user: str, pwd: str
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for path in (
        "/cgi-bin/magicBox.cgi?action=getSystemInfo",
        "/cgi-bin/ptz.cgi?action=getStatus&channel=1",
        "/cgi-bin/snapshot.cgi?channel=1",
    ):
        try:
            async with session.get(
                f"http://{host}{path}",
                timeout=aiohttp.ClientTimeout(total=6),
            ) as resp:
                entry: dict[str, Any] = {
                    "status_noauth": resp.status,
                    "www_authenticate": resp.headers.get("WWW-Authenticate"),
                    "server": resp.headers.get("Server"),
                }
        except Exception as err:  # noqa: BLE001
            entry = {"error": repr(err)}
        out[path] = entry
    # Digest attempt via httpx-like manual flow is heavy; aiohttp has DigestAuthMiddleware in 3.12+
    try:
        from aiohttp import DigestAuthMiddleware  # type: ignore[attr-defined]

        async with aiohttp.ClientSession(
            middlewares=(DigestAuthMiddleware(user, pwd),)
        ) as dsess:
            for path in (
                "/cgi-bin/magicBox.cgi?action=getSystemInfo",
                "/cgi-bin/ptz.cgi?action=getStatus&channel=1",
            ):
                try:
                    async with dsess.get(
                        f"http://{host}{path}", timeout=aiohttp.ClientTimeout(total=6)
                    ) as resp:
                        body = await resp.text(errors="replace")
                        out[path]["status_digest"] = resp.status
                        out[path]["body"] = body[:1500]
                except Exception as err:  # noqa: BLE001
                    out[path]["digest_error"] = repr(err)
    except ImportError:
        out["digest"] = "DigestAuthMiddleware not available"
    return out


async def _rpc_dump(rpc, include_members: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for method in (
        "magicBox.getDeviceType",
        "magicBox.getDeviceClass",
        "magicBox.getSoftwareVersion",
        "magicBox.getHardwareVersion",
        "magicBox.getSerialNo",
        "magicBox.getVendor",
        "magicBox.getProductDefinition",
        "system.listService",
    ):
        try:
            out[method] = _short(await rpc(method, None), 3000)
        except Exception as err:  # noqa: BLE001
            out[method] = {"exception": repr(err)}
    if include_members:
        try:
            out["configManager.getMemberNames"] = await rpc(
                "configManager.getMemberNames", None
            )
        except Exception as err:  # noqa: BLE001
            out["configManager.getMemberNames"] = {"exception": repr(err)}
    methods: dict[str, Any] = {}
    for comp in COMPONENTS:
        try:
            resp = await rpc(f"{comp}.listMethod", None)
            methods[comp] = (resp.get("params") or {}).get("method") or resp.get("error")
        except Exception as err:  # noqa: BLE001
            methods[comp] = repr(err)
    out["listMethod"] = methods
    return out


async def async_probe(
    session: aiohttp.ClientSession,
    host: str,
    username: str,
    password: str,
    *,
    full: bool = True,
) -> dict[str, Any]:
    """Run all checks and return a JSON-able report (no secrets)."""
    report: dict[str, Any] = {"host": host}
    ports = await asyncio.gather(*(_port_open(host, p) for p in PROBE_PORTS))
    report["ports"] = dict(zip((str(p) for p in PROBE_PORTS), ports))

    if report["ports"].get("80"):
        report["http_cgi"] = await _http_checks(session, host, username, password)
        http = DahuaHttpRpcClient(session, host, username, password)
        try:
            await http.connect()
            report["http_rpc2_login"] = "ok"
            if full:
                report["http_rpc2"] = await _rpc_dump(http.rpc)
        except Exception as err:  # noqa: BLE001
            report["http_rpc2_login"] = repr(err)
        finally:
            await http.close()

    if report["ports"].get("37777"):
        client = DahuaH5AClient(host, username, password)
        try:
            await client.connect()
            report["netsdk_login"] = "ok"
            if full:
                report["netsdk"] = await _rpc_dump(client.rpc)
        except Exception as err:  # noqa: BLE001
            report["netsdk_login"] = repr(err)
        finally:
            try:
                await client.close()
            except Exception:  # noqa: BLE001
                pass
    return report
