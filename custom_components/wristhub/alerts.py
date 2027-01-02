"""Which alerts there are, and when each one goes off."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import re
import secrets
from typing import TYPE_CHECKING

from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, State, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import Problem, door_kind, is_bell

if TYPE_CHECKING:
    from .manager import Manager

MAX_ALERTS = 50
MAX_REPEATS = 12
MINUTE = 60
_LOST = (STATE_UNAVAILABLE, STATE_UNKNOWN)
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_ARMED = ("armed_home", "armed_away", "armed_night", "armed_vacation", "armed_custom_bypass")

# What a kind of device can do: key -> (the states that count, the words for it)
_ALARM = {
    "triggered": (("triggered",), "is going off"), "armed": (_ARMED, "was armed"),
    "disarmed": (("disarmed",), "was disarmed"), "pending": (("pending",), "is about to go off"),
}
_DOOR = {"open": (("on", "open", "opening"), "is open"), "closed": (("off", "closed"), "is closed")}
_LOCK = {"unlocked": (("unlocked", "open"), "is unlocked"), "locked": (("locked",), "is locked"), "jammed": (("jammed",), "is jammed")}
_PLAIN = {"on": (("on",), "is on"), "off": (("off",), "is off")}
_RING = {"ring": ((), "rang")}
_WORRY = {
    "moisture": "found water", "smoke": "found smoke", "gas": "found gas", "carbon_monoxide": "found carbon monoxide",
    "motion": "saw movement", "occupancy": "saw someone", "problem": "has a problem", "battery": "has a low battery",
    "tamper": "was tampered with", "safety": "isn't safe", "sound": "heard something", "vibration": "felt something",
}
_OPENINGS = ("door", "garage_door", "opening", "window")


def choices(state: State) -> dict[str, tuple[tuple[str, ...], str]]:
    """Return what can set off an alert for this device."""
    kind = state.attributes.get("device_class")
    if is_bell(state.domain, state.entity_id, state.attributes):
        return _RING
    if state.domain == "alarm_control_panel":
        return _ALARM
    if state.domain == "lock":
        return _LOCK
    if state.domain == "cover" or door_kind(state.domain, state.attributes) or (state.domain == "binary_sensor" and kind in _OPENINGS):
        return _DOOR
    if state.domain == "binary_sensor" and kind in _WORRY:
        return {"on": (("on",), _WORRY[kind])}
    if state.domain in ("binary_sensor", "switch", "light", "input_boolean", "fan", "siren"):
        return _PLAIN
    return {}


class Alerts:
    """Watches the house and decides who to tell."""

    def __init__(self, manager: Manager) -> None:
        """Nothing runs until start."""
        self.manager = manager
        self.hass = manager.hass
        self.rules: dict[str, dict] = {}
        self._waiting: dict[str, Callable[[], None]] = {}
        self._repeats: dict[str, int] = {}
        self._tasks: set[asyncio.Task] = set()
        self._stop: Callable[[], None] | None = None

    def start(self) -> None:
        """Begin listening. A door that's already open starts its wait now."""
        self._stop = self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed)
        self.restart()

    def close(self) -> None:
        """Stop everything."""
        if self._stop:
            self._stop()
            self._stop = None
        for rule_id in list(self._waiting):
            self._cancel(rule_id)
        for task in self._tasks:
            task.cancel()

    def restart(self) -> None:
        """Count again from now, after the alerts changed."""
        for rule_id in list(self._waiting):
            self._cancel(rule_id)
        for rule_id, rule in self.rules.items():
            if rule["minutes"] and self._matches(rule):
                self._wait(rule_id, rule["minutes"])

    def _source(self, rule: dict) -> str:
        """Return the device to listen to: a door's own sensor knows better than the door."""
        return self.manager.sensors.get(rule["device"], rule["device"])

    def _states(self, rule: dict) -> tuple[str, ...]:
        state = self.hass.states.get(rule["device"])
        return choices(state).get(rule["when"], ((), ""))[0] if state else ()

    def _matches(self, rule: dict) -> bool:
        now = self.hass.states.get(self._source(rule))
        return now is not None and now.state in self._states(rule)

    @callback
    def _changed(self, event: Event) -> None:
        for rule_id, rule in self.rules.items():
            if event.data["entity_id"] != self._source(rule):
                continue
            old, new = event.data["old_state"], event.data["new_state"]
            if rule["when"] == "ring":
                if self.manager.pressed(old, new):
                    self._fire(rule_id)
                continue
            states = self._states(rule)
            if new is None or new.state not in states:
                # Losing touch with an alarm that's going off doesn't mean it stopped.
                if new is None or new.state not in _LOST:
                    self._cancel(rule_id)
                continue
            if old is not None and old.state in states:
                continue
            if rule["minutes"]:
                if rule_id not in self._waiting:
                    self._wait(rule_id, rule["minutes"])
            elif rule["when"] == "triggered" or (old is not None and old.state not in _LOST):
                # After a restart everything seems to change. Only a real alarm counts then.
                if rule_id not in self._waiting:
                    self._fire(rule_id)

    def _wait(self, rule_id: str, minutes: int) -> None:
        @callback
        def over(_now) -> None:
            self._waiting.pop(rule_id, None)
            if (rule := self.rules.get(rule_id)) and self._matches(rule):
                self._fire(rule_id)

        self._waiting[rule_id] = async_call_later(self.hass, minutes * MINUTE, over)

    def _cancel(self, rule_id: str) -> None:
        if stop := self._waiting.pop(rule_id, None):
            stop()
        self._repeats.pop(rule_id, None)

    def _quiet(self, rule: dict) -> bool:
        if not rule["quiet"]:
            return False
        start, end = rule["quiet"]
        now = dt_util.now().strftime("%H:%M")
        return start <= now < end if start <= end else now >= start or now < end

    def _fire(self, rule_id: str) -> None:
        rule = self.rules[rule_id]
        if not self._quiet(rule):
            message = self._message(rule, still=self._repeats.get(rule_id, 0) > 0)
            task = self.hass.async_create_task(self._deliver(rule_id, message))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        if rule["again"] and rule["when"] != "ring" and self._repeats.get(rule_id, 0) < MAX_REPEATS:
            self._repeats[rule_id] = self._repeats.get(rule_id, 0) + 1
            self._wait(rule_id, rule["again"])

    def _message(self, rule: dict, still: bool = False) -> dict:
        state = self.hass.states.get(rule["device"])
        name = state.name if state else "Something at home"
        words = choices(state).get(rule["when"], ((), "changed"))[1] if state else "changed"
        if still:
            words = words.replace("is ", "is still ", 1)
        text = rule["text"] or f"{name} {words}" + (f" for {rule['minutes']} min" if rule["minutes"] and not still else "")
        show = rule["device"]
        if rule["when"] == "ring":
            show = next((c.entity_id for c in self.manager.cameras_of(rule["device"])), "")
            if show:
                self.manager.live.warm(show)
        return {"title": "Home Alarm" if state and state.domain == "alarm_control_panel" else name, "body": text, "open": show}

    async def test(self, rule_id: str) -> int:
        """Send an alert now, marked as a test."""
        message = self._message(self.rules[rule_id])
        return await self._deliver(rule_id, {**message, "title": "Test: " + message["title"]})

    async def _deliver(self, rule_id: str, message: dict) -> int:
        """Send an alert to everyone chosen for it. Returns how many watches got it."""
        if (rule := self.rules.get(rule_id)) is None:
            return 0
        watches = [
            (key_id, watch) for key_id, watch in self.manager.watches.items()
            if not watch["cancelled"] and watch.get("push") and (watch.get("child") or watch.get("user")) in rule["who"]
        ]
        sent = await asyncio.gather(*(
            self.manager.push.send(watch, message, urgent=rule["urgent"], group=rule_id) for _, watch in watches
        ))
        if None in sent:
            for (key_id, watch), result in zip(watches, sent, strict=True):
                if result is None and self.manager.watches.get(key_id) is watch:
                    watch.pop("push", None)
            await self.manager.save()
        return sum(result is True for result in sent)

    def page(self) -> dict:
        """Return what the WristHub page shows."""
        devices = []
        for state in self.hass.states.async_all():
            if options := choices(state):
                devices.append({
                    "id": state.entity_id, "name": state.name, "alarm": state.domain == "alarm_control_panel",
                    "when": [{"id": key, "words": words} for key, (_, words) in options.items()],
                })
        return {
            "ready": self.manager.push.ready, "report": self.manager.push.report,
            "rules": [{"id": i, **rule} for i, rule in self.rules.items()],
            "devices": sorted(devices, key=lambda d: d["name"].casefold()),
            "reach": sorted({
                w.get("child") or w.get("user") for w in self.manager.watches.values() if not w["cancelled"] and w.get("push")
            }),
        }

    async def save(self, body: dict, people: set[str]) -> dict:
        """Create or change one alert."""
        rule_id = body.get("id")
        if rule_id is not None and rule_id not in self.rules:
            raise Problem("That alert no longer exists.")
        new = {
            "minutes": 0, "again": 0, "urgent": True, "quiet": None, "text": "", "who": [],
            **self.rules.get(rule_id, {}),
            **{k: body[k] for k in ("device", "when", "minutes", "again", "urgent", "quiet", "text", "who") if k in body},
        }
        state = self.hass.states.get(new["device"]) if isinstance(new.get("device"), str) else None
        if state is None or not isinstance(new.get("when"), str) or new["when"] not in choices(state):
            raise Problem("Choose a device and what it should do.")
        whole = lambda v, top: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= top
        quiet = new["quiet"]
        if not (
            whole(new["minutes"], 1440) and whole(new["again"], 1440) and isinstance(new["urgent"], bool)
            and isinstance(new["text"], str) and len(new["text"]) <= 120
            and isinstance(new["who"], list) and all(isinstance(p, str) for p in new["who"])
            and (quiet is None or (
                isinstance(quiet, list) and len(quiet) == 2
                and all(isinstance(t, str) and _TIME.fullmatch(t) for t in quiet) and quiet[0] != quiet[1]
            ))
        ):
            raise Problem("Those details aren't valid.")
        new["who"] = [p for p in dict.fromkeys(new["who"]) if p in people]
        new["text"] = new["text"].strip()
        if new["when"] == "ring":
            new["minutes"] = new["again"] = 0
        if rule_id is None:
            if len(self.rules) >= MAX_ALERTS:
                raise Problem("That's too many alerts.")
            rule_id = secrets.token_hex(8)
        self.rules[rule_id] = new
        self.restart()
        return {"id": rule_id, **new}

    def remove(self, rule_id: object) -> None:
        """Delete one alert."""
        if self.rules.pop(rule_id, None) is None:
            raise Problem("That alert no longer exists.")
        self._cancel(rule_id)
