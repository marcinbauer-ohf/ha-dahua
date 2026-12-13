"""Declarative feature map: config table + path per entity, first match wins."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.const import EntityCategory

from .coordinator import has_path

Path = tuple[Any, ...]


@dataclass(frozen=True)
class TableFeature:
    key: str
    candidates: tuple[tuple[str, Path], ...]
    icon: str | None = None
    category: EntityCategory | None = None
    # Extra paths written with the same value (e.g. Encode main + sub streams).
    mirror_paths: tuple[Path, ...] = ()
    # Paths forced to a value whenever this feature is turned on.
    on_extras: tuple[tuple[Path, Any], ...] = ()
    invert: bool = False
    options: tuple[str, ...] = ()
    min_value: float = 0
    max_value: float = 100
    step: float = 1
    unit: str | None = None
    enabled_default: bool = True

    def resolve(self, tables: dict[str, Any]) -> tuple[str, Path] | None:
        for table, path in self.candidates:
            if table in tables and has_path(tables[table], path):
                return table, path
        return None


SWITCHES: tuple[TableFeature, ...] = (
    TableFeature("privacy_mode", (("LeLensMask", (0, "Enable")), ("AELensMask", (0, "Status"))), icon="mdi:eye-off"),
    TableFeature("motion_detection", (("MotionDetect", (0, "Enable")),), icon="mdi:motion-sensor"),
    TableFeature("smart_motion_detection", (("SmartMotionDetect", (0, "Enable")),), icon="mdi:motion-sensor"),
    TableFeature("human_detection", (("SmartMotionDetect", (0, "ObjectTypes", "Human")),), icon="mdi:human", on_extras=(((0, "Enable"), True),)),
    TableFeature("animal_detection", (("SmartMotionDetect", (0, "ObjectTypes", "Animal")),), icon="mdi:paw", on_extras=(((0, "Enable"), True),)),
    TableFeature("smart_tracking", (("LeSmartTrack", (0, "Enable")), ("SmartTrack", (0, "Enable")), ("SmartMotionDetect", (0, "SmartTrack"))), icon="mdi:target-account"),
    TableFeature("sound_detection", (("AudioDetect", (0, "Enable")),), icon="mdi:ear-hearing"),
    TableFeature("tamper_detection", (("BlindDetect", (0, "Enable")),), icon="mdi:cctv-off", category=EntityCategory.CONFIG),
    TableFeature("status_led", (("LightGlobal", (0, "Enable")),), icon="mdi:led-on", category=EntityCategory.CONFIG),
    TableFeature("mirror", (("VideoInOptions", (0, "Mirror")),), icon="mdi:flip-horizontal", category=EntityCategory.CONFIG),
    TableFeature("flip", (("VideoInOptions", (0, "Flip")),), icon="mdi:flip-vertical", category=EntityCategory.CONFIG),
    TableFeature("audio_denoise", (("AudioInDenoise", (0, "enable")), ("AudioInDenoise", (0, "Enable"))), icon="mdi:microphone-settings", category=EntityCategory.CONFIG),
    TableFeature(
        "stream_audio",
        (("Encode", (0, "MainFormat", 0, "AudioEnable")),),
        icon="mdi:microphone",
        category=EntityCategory.CONFIG,
        mirror_paths=((0, "ExtraFormat", 0, "AudioEnable"),),
    ),
)

NUMBERS: tuple[TableFeature, ...] = (
    TableFeature("microphone_volume", (("AudioInputVolume", (0,)),), icon="mdi:microphone", category=EntityCategory.CONFIG),
    TableFeature("speaker_volume", (("AudioOutputVolume", (0,)),), icon="mdi:volume-high", category=EntityCategory.CONFIG),
    TableFeature("motion_sensitivity", (("MotionDetect", (0, "MotionDetectWindow", 0, "Sensitive")),), icon="mdi:tune", category=EntityCategory.CONFIG),
    TableFeature("sound_sensitivity", (("AudioDetect", (0, "AnomalySensitive")),), icon="mdi:tune", category=EntityCategory.CONFIG, min_value=1),
    TableFeature("siren_duration", (("Sound", ("AlarmSoundDuration",)),), icon="mdi:timer", category=EntityCategory.CONFIG, min_value=1, max_value=300, unit="s"),
    TableFeature("siren_volume", (("Sound", ("AlarmSoundVolume",)),), icon="mdi:volume-high", category=EntityCategory.CONFIG),
)

SELECTS: tuple[TableFeature, ...] = (
    TableFeature("infrared_mode", (("Lighting", (0, 0, "Mode")), ("Lighting_V2", (0, 0, 0, "Mode"))), icon="mdi:weather-night", options=("Auto", "Manual", "Off")),
    TableFeature("day_night_mode", (("VideoInDayNight", (0, 0, "Mode")),), icon="mdi:theme-light-dark", options=("Brightness", "Color", "BlackWhite")),
    TableFeature("smart_motion_sensitivity", (("SmartMotionDetect", (0, "Sensitivity")),), icon="mdi:tune", options=("Low", "Middle", "High"), category=EntityCategory.CONFIG),
)
