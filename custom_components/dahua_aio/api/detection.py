"""Detection overrides with a durable copy of the camera's armed periods."""
from __future__ import annotations

import copy
from collections.abc import Awaitable, Callable
from typing import Any

from .exceptions import DahuaAuthError, DahuaH5AError

DETECTION_MODES = ("scheduled", "on", "off")


class DetectionController:
    """Keep the original plan separate from temporary manual detection modes."""

    def __init__(
        self,
        client: Any,
        save: Callable[[dict[str, Any]], Awaitable[None]],
        saved: dict[str, Any] | None = None,
    ) -> None:
        self.client = client
        self.save = save
        self.plan = copy.deepcopy(saved.get("plan")) if saved else None
        self.mode: str | None = None

    @staticmethod
    def _schedule(motion: Any) -> list[list[str]]:
        try:
            schedule = motion[0]["EventHandler"]["TimeSection"]
        except (KeyError, IndexError, TypeError) as error:
            raise DahuaH5AError("Camera does not expose a detection schedule") from error
        if not isinstance(schedule, list) or len(schedule) != 7 or any(
            not isinstance(day, list) or not day or not all(isinstance(item, str) for item in day)
            for day in schedule
        ):
            raise DahuaH5AError("Unknown detection schedule format; no changes made")
        return schedule

    @staticmethod
    def _always(schedule: list[list[str]]) -> list[list[str]]:
        return [
            ["1 00:00:00-23:59:59"] + ["0 00:00:00-23:59:59"] * (len(day) - 1)
            for day in schedule
        ]

    async def refresh(self) -> None:
        motion = await self.client.get_config("MotionDetect")
        smart = await self.client.get_config("SmartMotionDetect")
        schedule = self._schedule(motion)
        if self.plan is None:
            plan = {
                "schedule": copy.deepcopy(schedule),
                "motion_enabled": bool(motion[0]["Enable"]),
                "smart_enabled": bool(smart[0]["Enable"]),
            }
            # Persistence must succeed before the first override can touch the camera.
            await self.save({"plan": copy.deepcopy(plan)})
            self.plan = plan
        if not motion[0]["Enable"] and not smart[0]["Enable"]:
            self.mode = "off"
        elif schedule == self.plan["schedule"] and (
            bool(motion[0]["Enable"]) == self.plan["motion_enabled"]
            and bool(smart[0]["Enable"]) == self.plan["smart_enabled"]
        ):
            self.mode = "scheduled"
        elif schedule == self._always(self.plan["schedule"]) and motion[0]["Enable"]:
            self.mode = "on"
        else:
            self.mode = None

    async def set_mode(self, mode: str) -> bool:
        if mode not in DETECTION_MODES:
            raise ValueError(f"Unknown detection mode: {mode}")
        if self.plan is None:
            await self.refresh()
        original_motion = await self.client.get_config("MotionDetect")
        original_smart = await self.client.get_config("SmartMotionDetect")
        self._schedule(original_motion)
        motion, smart = copy.deepcopy(original_motion), copy.deepcopy(original_smart)
        if mode == "scheduled":
            motion[0]["EventHandler"]["TimeSection"] = copy.deepcopy(self.plan["schedule"])
            motion[0]["Enable"] = self.plan["motion_enabled"]
            smart[0]["Enable"] = self.plan["smart_enabled"]
        elif mode == "on":
            motion[0]["EventHandler"]["TimeSection"] = self._always(self.plan["schedule"])
            motion[0]["Enable"] = True
            smart[0]["Enable"] = True
        else:
            motion[0]["Enable"] = False
            smart[0]["Enable"] = False
        changed = []
        try:
            for name, before, after in (
                ("MotionDetect", original_motion, motion),
                ("SmartMotionDetect", original_smart, smart),
            ):
                if before != after:
                    # Remember attempted writes too: a timeout can follow an applied write.
                    changed.append((name, before))
                    await self.client.set_config(name, after)
            actual_motion = await self.client.get_config("MotionDetect")
            actual_smart = await self.client.get_config("SmartMotionDetect")
            if (
                self._schedule(actual_motion) != self._schedule(motion)
                or bool(actual_motion[0]["Enable"]) != bool(motion[0]["Enable"])
                or bool(actual_smart[0]["Enable"]) != bool(smart[0]["Enable"])
            ):
                raise DahuaH5AError("Camera did not confirm the requested detection mode")
        except DahuaAuthError:
            # Never perform rollback logins after an authentication rejection.
            self.mode = None
            raise
        except Exception:
            self.mode = None
            for name, original in reversed(changed):
                await self.client.set_config(name, original)
            raise
        await self.refresh()
        return True
