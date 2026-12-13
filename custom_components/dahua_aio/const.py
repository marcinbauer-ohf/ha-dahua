"""Constants for Dahua All-in-One."""

from __future__ import annotations

DOMAIN = "dahua_aio"

DEFAULT_PORT = 37777
DEFAULT_HTTP_PORT = 80
DEFAULT_RTSP_PORT = 554
DEFAULT_USERNAME = "admin"
DEFAULT_SCAN_INTERVAL = 30

CONF_RTSP_PORT = "rtsp_port"
CONF_HTTP_PORT = "http_port"
CONF_TRANSPORT = "transport"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_ONVIF_ENTRY = "onvif_entry"

TRANSPORT_NETSDK = "netsdk"
TRANSPORT_HTTP = "http"

SERVICE_PROBE = "probe"
SERVICE_RPC = "rpc"
SERVICE_PTZ_MOVE = "ptz_move"
SERVICE_PTZ_GOTO_PRESET = "ptz_goto_preset"
SERVICE_PTZ_SET_PRESET = "ptz_set_preset"
SERVICE_PTZ_REMOVE_PRESET = "ptz_remove_preset"
