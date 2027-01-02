"""People, what each may use, and their watches."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable
import re
import secrets

from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.core import Context, HomeAssistant, State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .alerts import Alerts
from .announce import Announcer
from .const import ALARM_ROOM, ATTRIBUTES, COLORS, DOMAIN, FULL_DOMAINS, MUSIC_ROOM, Problem, SERVICES, TARGET_KEYS, door_kind, is_bell, is_sensitive
from .live import Live
from .music import Music
from .pairing import Pairing
from .pin import AlarmPin
from .push import Push, valid_token
from .sealed import Freshness, derive

MAX_FAVOURITES = 10
MAX_CANCELLED = 50
# A doorbell event older than this is one Home Assistant restored after a restart.
RING_SECONDS = 30
# How long a panel may take to show that it accepted a PIN.
ALARM_SECONDS = 8


class Manager:
    """The single source of truth. Every child request is checked here."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Prepare storage."""
        self.hass = hass
        self._store: Store = Store(hass, 1, DOMAIN, private=True)
        self.children: dict[str, dict] = {}
        # key id -> secret, who it belongs to, and whether it was cancelled
        self.watches: dict[str, dict] = {}
        # door -> the binary sensor that knows whether it's really open
        self.sensors: dict[str, str] = {}
        # camera -> {"door": what it opens, "ring": its doorbell button}. No "ring" means find it.
        self.bells: dict[str, dict[str, str]] = {}
        self.fresh = Freshness()
        self.pairing: Pairing | None = None
        self.live = Live(hass)
        self.pin = AlarmPin(hass)
        self.push = Push(hass)
        self.alerts = Alerts(self)
        self.music = Music(self)
        self.announcer = Announcer(self)
        self._listeners: set[Callable[[], None]] = set()

    async def load(self) -> None:
        """Read saved children."""
        data = await self._store.async_load() or {}
        self.children = data.get("children", {})
        self.watches = data.get("watches", {})
        self.sensors = data.get("sensors", {})
        self.bells = data.get("bells", {})
        self.pin.saved = data.get("alarm_pin")
        self.alerts.rules = data.get("alerts", {})
        self.music.chosen = data.get("music", {}).get("chosen", {})
        self.music.usual = data.get("music", {}).get("usual")
        await self.push.load()
        for child in self.children.values():
            child.pop("token", None)

    async def save(self) -> None:
        """Write everything to disk."""
        await self._store.async_save({
            "children": self.children, "watches": self.watches, "sensors": self.sensors, "bells": self.bells,
            "alarm_pin": self.pin.saved, "alerts": self.alerts.rules,
            "music": {"chosen": self.music.chosen, "usual": self.music.usual},
        })

    async def _changed(self) -> None:
        await self.save()
        self.notify()

    @callback
    def notify(self) -> None:
        """Tell connected watches to re-check what they may see."""
        for listener in list(self._listeners):
            listener()

    @callback
    def listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call back when any child's access changes."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    # What a child may use

    def area_of(self, entity_id: str) -> str | None:
        """Return the room of an entity, or of its device."""
        if self.music.is_room(entity_id):
            return MUSIC_ROOM["id"]
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None:
            return None
        if entry.area_id:
            return entry.area_id
        if entry.device_id and (device := dr.async_get(self.hass).async_get(entry.device_id)):
            return device.area_id
        return None

    def _offered(self, state: State) -> bool:
        if state.domain not in SERVICES:
            return False
        entry = er.async_get(self.hass).async_get(state.entity_id)
        return entry is None or (entry.hidden_by is None and entry.entity_category is None)

    def allowed(self, child: dict, state: State | None) -> bool:
        """Decide one device. A device choice beats the room it is in."""
        if state is None or not self._offered(state):
            return False
        choice = child["devices"].get(state.entity_id)
        if choice is not None:
            return choice
        if is_sensitive(state.domain, state.attributes):
            return False
        return self.area_of(state.entity_id) in child["rooms"]

    def export(self, owner: str | User, state: State) -> dict:
        """Return only what this person's watch needs."""
        attributes = {k: state.attributes[k] for k in ATTRIBUTES if k in state.attributes}
        if door := door_kind(state.domain, state.attributes):
            attributes["door"] = door
            if sensor := self.sensors.get(state.entity_id):
                now = self.hass.states.get(sensor)
                attributes["door_state"] = {"on": "open", "off": "closed"}.get(now.state if now else "", "unknown")
        if state.domain == "alarm_control_panel":
            # These two make the watch ask. Arming needs the PIN as well, not only disarming.
            if attributes.get("code_format") is not None:
                attributes["code_arm_required"] = True
            elif self.pin.saved:
                attributes.update(code_format="number", code_arm_required=True)
        if self.music.is_room(state.entity_id):
            attributes.update(self.music.export(owner, state))
        # The door is named only to someone who may use it.
        if (opens := self._opener(state.entity_id)) and self.visible(owner, opens):
            attributes["opens"] = opens.entity_id
        return {"entity_id": state.entity_id, "state": state.state, "attributes": attributes}

    def home(self, owner: str | User) -> dict:
        """Return everything one watch shows."""
        areas = ar.async_get(self.hass)
        rooms: dict[str, dict] = {}
        entities = []
        for state in self.hass.states.async_all():
            if not self.visible(owner, state):
                continue
            entities.append(self.export(owner, state))
            if state.domain == "alarm_control_panel":
                rooms.setdefault(ALARM_ROOM["id"], {**ALARM_ROOM, "entities": []})["entities"].append(state.entity_id)
                continue
            area_id = self.area_of(state.entity_id)
            if area_id == MUSIC_ROOM["id"]:
                rooms.setdefault(area_id, {**MUSIC_ROOM, "entities": []})["entities"].append(state.entity_id)
            elif area_id and (area := areas.async_get_area(area_id)):
                room = rooms.setdefault(area_id, {"id": area_id, "name": area.name, "entities": []})
                room["entities"].append(state.entity_id)
        if isinstance(owner, str):
            child = self.children[owner]
            who = {"kind": "child", "admin": False, "siri": child.get("siri", False), **{k: child[k] for k in ("name", "color", "favourites")}}
        else:
            who = {"kind": "grownup", "admin": owner.is_admin, "name": owner.name or "", "color": "teal", "favourites": [], "siri": True}
        return {
            "type": "home", **who, "entities": entities,
            "alerts": self.wants_alerts(owner), "announce": self.may_announce(owner) and bool(self.music.rooms(owner)),
            "rooms": sorted(rooms.values(), key=lambda r: r["name"].casefold()),
        }

    async def run(self, child_id: str, entity_id: object, service: object, data: object) -> None:
        """Do one thing for a child, after checking every part of it."""
        child = self.children[child_id]
        if not isinstance(entity_id, str) or not isinstance(service, str) or not isinstance(data, dict):
            raise Problem("That request isn't valid.")
        state = self.hass.states.get(entity_id)
        if state is None or not self.allowed(child, state):
            raise Problem("Ask a grown-up to turn this on for you.")
        keys = SERVICES[state.domain].get(service)
        if keys is None or any(k not in keys or not keys[k](v) for k, v in data.items()):
            raise Problem("That isn't possible from this watch.")
        if state.domain == "alarm_control_panel":
            await self._alarm(child_id, state, service, data, None)
            return
        self.hass.bus.async_fire(
            f"{DOMAIN}_child_action",
            {"child": child["name"], "entity_id": state.entity_id, "service": service},
        )
        await self.hass.services.async_call(
            state.domain, service, {**data, "entity_id": state.entity_id}, blocking=True
        )

    async def _alarm(self, person: str, state: State, service: str, data: dict, context: Context | None) -> None:
        """Arm or disarm, never without a PIN.

        An alarm that asks for a PIN gets the one typed on the watch and checks it itself.
        WristHub's own PIN is only for alarms that never ask.
        """
        code = data.get("code")
        rest = {k: v for k, v in data.items() if k != "code"}
        own = state.attributes.get("code_format") is not None
        if not own:
            if not self.pin.saved:
                raise Problem("Set an alarm PIN on the WristHub page in Home Assistant first.")
            await self.pin.check(person, code)
            try:
                await self._call_alarm(person, state, service, rest, context)
            except ServiceValidationError as err:
                if err.translation_key != "code_arm_required":
                    raise
                # It insists on some code, though it has none to check it against.
                await self._call_alarm(person, state, service, {**rest, "code": code}, context)
            return
        if not isinstance(code, str) or not code:
            raise Problem("Enter your alarm PIN.")
        async with self.pin.panel_turn():
            self.pin.wait_over(person)
            # Counted first and forgiven on success, as some panels never say a PIN was wrong.
            _, wait = self.pin.count_wrong(person)
            try:
                await self._call_alarm(person, state, service, {**rest, "code": code}, context)
            except ServiceValidationError as err:
                raise Problem("Wrong PIN." + (" That was the last try for now." if wait else "")) from err
            for _ in range(ALARM_SECONDS * 5):
                now = self.hass.states.get(state.entity_id)
                if now is not None and (now.state == "disarmed" if service == "alarm_disarm" else now.state.startswith("arm")):
                    self.pin.wrong.pop(person, None)
                    return
                await asyncio.sleep(0.2)
        raise Problem("The alarm didn't change. Check your PIN, and that every door and window is closed.")

    async def _call_alarm(self, person: str, state: State, service: str, data: dict, context: Context | None) -> None:
        if context is None:
            name = self.children[person]["name"]
            self.hass.bus.async_fire(
                f"{DOMAIN}_child_action", {"child": name, "entity_id": state.entity_id, "service": service},
            )
        await self.hass.services.async_call(
            state.domain, service, {**data, "entity_id": state.entity_id}, blocking=True, context=context
        )

    def alarm(self) -> dict:
        """Return what the WristHub page shows about the alarm."""
        found = [s for s in self.hass.states.async_all("alarm_control_panel") if self._offered(s)]
        # Alarms with a PIN of their own need nothing set here.
        needs = any(s.attributes.get("code_format") is None for s in found)
        return {"found": bool(found), "needs": needs, "pin": bool(self.pin.saved)}

    async def set_pin(self, pin: object) -> None:
        """Save or remove the alarm PIN. Only the WristHub page can, never a watch."""
        await self.pin.set(pin)
        await self._changed()

    async def ask(self, child_id: str, text: object) -> str:
        """Understand a few plain commands, limited to this child's devices.

        Home Assistant's own Assist is not used: it would act on any device.
        """
        if not isinstance(text, str) or len(text) > 200:
            raise Problem("I didn't catch that.")
        child = self.children[child_id]
        if (answer := await self.music.say(child_id, text)) is not None:
            return answer
        words = "".join(c if c.isalnum() else " " for c in text.casefold()).split()
        said = f" {' '.join(words)} "
        mine = [s for s in self.hass.states.async_all() if self.allowed(child, s) and SERVICES[s.domain]]
        found = [s for s in mine if f" {s.name.casefold()} " in said]
        if found:
            target = max(found, key=lambda s: len(s.name))
        else:
            kinds = {"light": "light", "lights": "light", "lamp": "light", "fan": "fan", "music": "media_player"}
            kind = next((kinds[w] for w in words if w in kinds), None)
            options = [s for s in mine if s.domain == kind]
            if len(options) != 1:
                return "Which one? Say its name." if options else "I can't find that one."
            target = options[0]
        if target.domain in ("lock", "climate", "alarm_control_panel") or door_kind(target.domain, target.attributes):
            return "Use the button for that one."
        off = bool({"off", "stop", "close", "pause"} & set(words))
        on = bool({"on", "start", "open", "play", "run"} & set(words))
        if on == off:
            return "Say on or off."
        service = {
            "cover": "close_cover" if off else "open_cover",
            "media_player": "media_play_pause",
            "vacuum": "return_to_base" if off else "start",
            "button": "press",
            "input_button": "press",
        }.get(target.domain, "turn_off" if off else "turn_on")
        if target.domain == "media_player" and (target.state == "playing") != off:
            return "It's already like that."
        if service not in SERVICES[target.domain]:
            return "I can't do that one."
        await self.run(child_id, target.entity_id, service, {})
        return "Done!"

    # Parents

    async def full_access(self) -> list[dict]:
        """Home Assistant users, and how many watches use each one's own sign-in."""
        return [
            {
                "id": user.id,
                "name": user.name or "No name",
                "admin": user.is_admin,
                "watches": self._active(user=user.id),
            }
            for user in await self.hass.auth.async_get_users()
            if user.is_active and not user.system_generated
        ]

    def doors(self) -> dict:
        """Return every door with its sensor, and the sensors to choose from."""
        doors, sensors = [], []
        for state in self.hass.states.async_all():
            if self._offered(state) and door_kind(state.domain, state.attributes):
                doors.append({"id": state.entity_id, "name": state.name, "sensor": self.sensors.get(state.entity_id, "")})
            elif state.domain == "binary_sensor" and (
                state.entity_id in self.sensors.values()
                or state.attributes.get("device_class") in ("door", "garage_door", "opening", "window")
                or any(word in f"{state.entity_id} {state.name}".casefold() for word in ("door", "garage", "gate"))
            ):
                sensors.append({"id": state.entity_id, "name": state.name, "state": state.state})
        key = lambda x: x["name"].casefold()
        return {"doors": sorted(doors, key=key), "sensors": sorted(sensors, key=key)}

    async def set_sensor(self, door: object, sensor: object) -> None:
        """Choose the sensor that says whether a door is open. An empty one clears it."""
        state = self.hass.states.get(door) if isinstance(door, str) else None
        if state is None or not door_kind(state.domain, state.attributes):
            raise Problem("That door no longer exists.")
        if not sensor:
            self.sensors.pop(door, None)
        elif isinstance(sensor, str) and sensor.startswith("binary_sensor.") and self.hass.states.get(sensor):
            self.sensors[door] = sensor
        else:
            raise Problem("That sensor can't be used.")
        self.alerts.restart()
        await self._changed()

    # Cameras and doorbells

    def _opens(self, state: State | None) -> bool:
        return state is not None and self._offered(state) and (
            state.domain == "lock" or door_kind(state.domain, state.attributes) is not None
        )

    def _opener(self, camera: str) -> State | None:
        """Return the door or lock chosen for a camera, while it still is one."""
        state = self.hass.states.get(self.bells.get(camera, {}).get("door") or "none.none")
        return state if self._opens(state) else None

    def _button(self, camera: str) -> str:
        """Return the doorbell button of a camera: the chosen one, or its own device's."""
        chosen = self.bells.get(camera, {}).get("ring")
        if chosen is not None:
            return chosen
        registry = er.async_get(self.hass)
        entry = registry.async_get(camera)
        if entry is None or entry.device_id is None:
            return ""
        family = sorted(e.entity_id for e in er.async_entries_for_device(registry, entry.device_id))
        # A doorbell can have several pictures. Only the main one should pop up.
        main = [e for e in family if e.startswith("camera.") and "package" not in e]
        if not main or main[0] != camera:
            return ""
        return next((
            e for e in family
            if e.startswith("event.") and (s := self.hass.states.get(e)) and is_bell("event", e, s.attributes)
        ), "")

    def pressed(self, old: State | None, new: State | None) -> bool:
        """Return whether this change is somebody pressing a doorbell."""
        if old is None or new is None or old.state == new.state:
            return False
        if not is_bell(new.domain, new.entity_id, new.attributes):
            return False
        if new.domain == "event":
            # UniFi Access also reports the end of a ring.
            if str(new.attributes.get("event_type")).endswith("stop"):
                return False
            when = dt_util.parse_datetime(new.state)
            if when is None or abs((dt_util.utcnow() - when).total_seconds()) > RING_SECONDS:
                return False
        elif (old.state, new.state) != ("off", "on"):
            return False
        return True

    def cameras_of(self, bell: str) -> list[State]:
        """Return the cameras that belong to a doorbell button."""
        return [c for c in self.hass.states.async_all("camera") if self._button(c.entity_id) == bell]

    def rang(self, old: State | None, new: State | None) -> list[State]:
        """Return the cameras to show if this change is somebody pressing a doorbell."""
        return self.cameras_of(new.entity_id) if self.pressed(old, new) else []

    def cameras(self) -> dict:
        """Return every camera with its door and doorbell, and what to choose from."""
        cameras, openers, buttons = [], [], []
        for state in self.hass.states.async_all():
            item = {"id": state.entity_id, "name": state.name}
            if state.domain == "camera" and self._offered(state):
                door = self._opener(state.entity_id)
                cameras.append({**item, "door": door.entity_id if door else "", "ring": self._button(state.entity_id), "live": self.live.report.get(state.entity_id, "")})
            elif self._opens(state):
                openers.append(item)
            elif is_bell(state.domain, state.entity_id, state.attributes):
                buttons.append(item)
        key = lambda x: x["name"].casefold()
        return {"cameras": sorted(cameras, key=key), "openers": sorted(openers, key=key), "buttons": sorted(buttons, key=key)}

    async def set_camera(self, camera: object, body: dict) -> None:
        """Choose what a camera's Open button works, or its doorbell. An empty one clears it."""
        state = self.hass.states.get(camera) if isinstance(camera, str) else None
        if state is None or state.domain != "camera":
            raise Problem("That camera no longer exists.")
        new = dict(self.bells.get(camera, {}))
        for key in ("door", "ring"):
            if key not in body:
                continue
            chosen = body[key]
            if not isinstance(chosen, str):
                raise Problem("That can't be used.")
            if chosen:
                target = self.hass.states.get(chosen)
                if not (self._opens(target) if key == "door" else target and is_bell(target.domain, chosen, target.attributes)):
                    raise Problem("That can't be used.")
            new[key] = chosen
        self.bells[camera] = new
        await self._changed()

    async def unpair_grownup(self, user_id: str) -> None:
        """Disconnect every watch of one Home Assistant user."""
        self._cancel(user=user_id)
        await self._changed()

    def overview(self) -> dict:
        """Return the people with limits and every device to choose from."""
        areas = ar.async_get(self.hass)
        rooms: dict[str | None, dict] = {
            a.id: {"id": a.id, "name": a.name, "devices": []} for a in areas.async_list_areas()
        }
        rooms[None] = {"id": "", "name": "No room", "devices": []}
        rooms[ALARM_ROOM["id"]] = {**ALARM_ROOM, "devices": []}
        rooms[MUSIC_ROOM["id"]] = {**MUSIC_ROOM, "devices": []}
        for state in self.hass.states.async_all():
            if self._offered(state):
                area = ALARM_ROOM["id"] if state.domain == "alarm_control_panel" else self.area_of(state.entity_id)
                rooms[area if area in rooms else None]["devices"].append({
                    "id": state.entity_id,
                    "name": state.name,
                    "sensitive": is_sensitive(state.domain, state.attributes),
                })
        for room in rooms.values():
            room["devices"].sort(key=lambda d: d["name"].casefold())
        no_room = rooms.pop(None)
        ordered = sorted((r for r in rooms.values() if r["devices"]), key=lambda r: r["name"].casefold())
        if no_room["devices"]:
            ordered.append(no_room)
        return {"children": [self._public(i) for i in self.children], "rooms": ordered}

    def _public(self, child_id: str) -> dict:
        child = self.children[child_id]
        return {
            "id": child_id,
            "paired": self._active(child=child_id) > 0,
            "siri": child.get("siri", False),
            "announce": child.get("announce", False),
            **{k: child[k] for k in ("name", "color", "rooms", "devices", "favourites")},
        }

    async def save_child(self, body: dict) -> dict:
        """Create or update a child. Missing fields keep their value."""
        child_id = body.get("id")
        if child_id is not None and child_id not in self.children:
            raise Problem("That person no longer exists.")
        old = self.children.get(child_id) or {
            "name": "", "color": COLORS[len(self.children) % len(COLORS)],
            "rooms": [], "devices": {}, "favourites": [],
        }
        new = {**old, **{k: body[k] for k in ("name", "color", "rooms", "devices", "favourites", "siri", "announce") if k in body}}
        texts = lambda v: isinstance(v, list) and len(v) <= 500 and all(isinstance(x, str) for x in v)
        if not (
            isinstance(new["name"], str) and 0 < len(new["name"].strip()) <= 24
            and isinstance(new.get("siri", False), bool) and isinstance(new.get("announce", False), bool)
            and new["color"] in COLORS and texts(new["rooms"]) and texts(new["favourites"])
            and isinstance(new["devices"], dict) and len(new["devices"]) <= 5000
            and all(isinstance(k, str) and isinstance(v, bool) for k, v in new["devices"].items())
        ):
            raise Problem("Those details aren't valid.")
        if len(new["favourites"]) > MAX_FAVOURITES:
            raise Problem(f"The first screen holds up to {MAX_FAVOURITES} devices. Remove one first.")
        # "" is the "No room" list. It can never be switched on as a whole.
        new["rooms"] = [r for r in new["rooms"] if r]
        new["name"] = new["name"].strip()
        if child_id is None:
            if len(self.children) >= 20:
                raise Problem("That's too many people.")
            child_id = secrets.token_hex(8)
        self.children[child_id] = new
        await self._changed()
        return self._public(child_id)

    async def remove_child(self, child_id: str) -> None:
        """Delete a child. Their watch stops working at once."""
        if self.children.pop(child_id, None) is None:
            raise Problem("That person no longer exists.")
        self._cancel(child=child_id)
        for rule in self.alerts.rules.values():
            rule["who"] = [p for p in rule["who"] if p != child_id]
        await self._changed()

    async def unpair(self, child_id: str) -> None:
        """Cancel a watch's pass but keep the child's settings."""
        if child_id not in self.children:
            raise Problem("That person no longer exists.")
        self._cancel(child=child_id)
        await self._changed()

    # Watches

    def _active(self, **owner: str) -> int:
        return sum(not w["cancelled"] and owner.items() <= w.items() for w in self.watches.values())

    def _cancel(self, **owner: str) -> None:
        """Cancelled watches are kept for a while, so they can be told why in a sealed reply."""
        for watch in self.watches.values():
            if owner.items() <= watch.items():
                watch["cancelled"] = True
                watch.pop("push", None)
        cancelled = [k for k, w in self.watches.items() if w["cancelled"]]
        for key_id in cancelled[:-MAX_CANCELLED]:
            del self.watches[key_id]

    async def _add_watch(self, code: object, **owner: str) -> None:
        if (secret := self.pairing.approve(code)) is None:
            raise Problem("No watch is showing that code. Check it, or start again on the watch.")
        self.watches[derive(secret, b"", "key id", 16).hex()] = {
            "secret": base64.b64encode(secret).decode(), "cancelled": False, **owner,
        }
        await self._changed()

    async def pair_child(self, child_id: str, code: object) -> None:
        """Connect the watch showing this code. It replaces the person's old one."""
        if child_id not in self.children:
            raise Problem("That person no longer exists.")
        old = [k for k, w in self.watches.items() if w.get("child") == child_id]
        await self._add_watch(code, child=child_id)
        for key_id in old:
            self.watches[key_id]["cancelled"] = True
            self.watches[key_id].pop("push", None)
        await self._changed()

    async def pair_grownup(self, user_id: str, code: object) -> None:
        """Connect a watch with everything this Home Assistant user can do."""
        user = await self.hass.auth.async_get_user(user_id)
        if user is None or not user.is_active or user.system_generated:
            raise Problem("That person can't be used.")
        await self._add_watch(code, user=user_id)

    def secret_for(self, key_id: bytes) -> bytes | None:
        """Return a watch's secret, cancelled ones included."""
        watch = self.watches.get(key_id.hex())
        return base64.b64decode(watch["secret"]) if watch else None

    async def owner(self, key_id: bytes) -> str | User | None:
        """Return a limited person's id, a Home Assistant user, or None if cancelled."""
        watch = self.watches.get(key_id.hex())
        if watch is None or watch["cancelled"]:
            return None
        if "child" in watch:
            return watch["child"] if watch["child"] in self.children else None
        user = await self.hass.auth.async_get_user(watch["user"])
        return user if user and user.is_active else None

    def may_announce(self, owner: str | User) -> bool:
        """Return whether this person may speak on the speakers. Off for limited people until a parent says so."""
        return not isinstance(owner, str) or self.children[owner].get("announce", False)

    def wants_alerts(self, owner: str | User) -> bool:
        """Return whether this person's watch should ask for permission to show alerts."""
        person = owner if isinstance(owner, str) else owner.id
        return self.push.ready and any(person in rule["who"] for rule in self.alerts.rules.values())

    async def set_push(self, key_id: bytes, token: object, kind: object) -> None:
        """Remember how Apple can reach a watch, or forget it."""
        watch = self.watches.get(key_id.hex())
        if watch is None:
            return
        if token is None:
            new = None
        elif valid_token(token, kind):
            new = {"token": token, "kind": kind}
        else:
            raise Problem("That request isn't valid.")
        if watch.get("push") == new:
            return
        # A watch that was paired again keeps its address, so the old one must not use it too.
        for other in self.watches.values():
            if new and other.get("push", {}).get("token") == token:
                other.pop("push")
        if new:
            watch["push"] = new
        else:
            watch.pop("push", None)
        await self.save()

    async def change_alert(self, body: dict) -> dict:
        """Save or remove an alert. Only the WristHub page can."""
        if body["action"] == "alert_remove":
            self.alerts.remove(body.get("id"))
            answer = {"ok": True}
        else:
            people = set(self.children) | {u["id"] for u in await self.full_access()}
            answer = await self.alerts.save(body, people)
        await self._changed()
        return answer

    async def change_music(self, body: dict) -> dict:
        """Change the music settings. Only the WristHub page can."""
        await self.music.change(body)
        await self._changed()
        return {"ok": True}

    async def test_alert(self, rule_id: object) -> dict:
        """Send one alert now."""
        if not isinstance(rule_id, str) or rule_id not in self.alerts.rules:
            raise Problem("That alert no longer exists.")
        if not self.push.ready:
            raise Problem("Add your Apple key first.")
        if not self.alerts.rules[rule_id]["who"]:
            raise Problem("Choose who gets this alert first.")
        if not (sent := await self.alerts.test(rule_id)):
            raise Problem(self.push.report or "No watch is ready. Open WristHub on it and allow notifications.")
        return {"sent": sent}

    async def forget(self, key_id: bytes) -> None:
        """A watch signed itself out."""
        self.watches.pop(key_id.hex(), None)
        await self._changed()

    # Full access, with the person's own Home Assistant rights

    def visible(self, owner: str | User, state: State) -> bool:
        """Decide whether a watch may see a device."""
        if isinstance(owner, str):
            return self.allowed(self.children[owner], state)
        if state.domain not in FULL_DOMAINS or not owner.permissions.check_entity(state.entity_id, POLICY_READ):
            return False
        entry = er.async_get(self.hass).async_get(state.entity_id)
        return entry is None or (entry.hidden_by is None and entry.entity_category is None)

    async def run_full(self, user: User, body: dict) -> None:
        """Run a service as this user. Home Assistant checks their permissions."""
        entity_id, service, data = body.get("entity_id"), body.get("service"), body.get("data", {})
        domain = body.get("domain")
        state = self.hass.states.get(entity_id) if isinstance(entity_id, str) else None
        if (
            state is None or not self.visible(user, state) or domain not in (state.domain, "homeassistant")
            or not isinstance(service, str) or not re.fullmatch(r"[a-z0-9_]+", service)
            or not isinstance(data, dict) or TARGET_KEYS & data.keys()
            or not self.hass.services.has_service(domain, service)
        ):
            raise Problem("That isn't possible from this watch.")
        if state.domain == "alarm_control_panel" and (self.pin.saved or state.attributes.get("code_format") is not None):
            await self._alarm(user.id, state, service, data, Context(user_id=user.id))
            return
        await self.hass.services.async_call(
            domain, service, {**data, "entity_id": state.entity_id}, blocking=True, context=Context(user_id=user.id)
        )
