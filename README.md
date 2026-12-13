# Dahua All-in-One

Local Home Assistant integration for Dahua, Imou and Lechange cameras: RTSP streams,
snapshots, working pan/tilt (PTZ), presets, switches, sensors and push events, in one
integration. It talks Dahua's own RPC, over the NetSDK port 37777 or HTTP `/RPC2`,
whichever the camera answers, so it also works on consumer Imou models whose ONVIF
reports no PTZ.

Setup can reuse the credentials of a camera already added through the ONVIF integration.

The NetSDK transport is vendored from [open-dahua-h5a](https://github.com/wojciehm/open-dahua-h5a)
(MIT, see `THIRD_PARTY_LICENSE_open-dahua.txt`).

## Developer services

- `dahua_aio.probe`: reports open ports, CGI, HTTP RPC2 and NetSDK support, and the RPC
  methods and config tables the device exposes.
- `dahua_aio.rpc`: sends any RPC method to a configured camera and returns the answer.

## PTZ presets

Every camera with PTZ gets:

- a **Preset &lt;name&gt;** button for each saved preset (moves the camera there),
- a **Preset name** text field, plus **Save preset** (stores the current position under that
  name, overwriting a preset with the same name) and **Delete preset** buttons,
- a **PTZ preset** dropdown, and the `dahua_aio.ptz_*_preset` services for automations.

Cameras with native preset support store them on the camera. Older Imou firmwares that cannot
recall presets get them emulated: Home Assistant stores the exact position and moves back to it.
