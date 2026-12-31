"""People, what each may use, and their watches."""

from __future__ import annotations

import base64
from collections.abc import Callable
import re
import secrets

from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.core import Context, HomeAssistant, State, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.storage import Store

from .const import ATTRIBUTES, COLORS, DOMAIN, FULL_DOMAINS, SERVICES, TARGET_KEYS, door_kind, is_sensitive
from .pairing import Pairing
from .sealed import Freshness, derive

MAX_FAVOURITES = 10
MAX_CANCELLED = 50


class Problem(Exception):
    """A request that can't be carried out. The text is shown to the person."""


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
        self.fresh = Freshness()
        self.pairing: Pairing | None = None
        self._listeners: set[Callable[[], None]] = set()

    async def load(self) -> None:
        """Read saved children."""
        data = await self._store.async_load() or {}
        self.children = data.get("children", {})
        self.watches = data.get("watches", {})
        self.sensors = data.get("sensors", {})
        for child in self.children.values():
            child.pop("token", None)

    async def _changed(self) -> None:
        await self._store.async_save({"children": self.children, "watches": self.watches, "sensors": self.sensors})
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

    def export(self, state: State) -> dict:
        """Return only what the watch needs."""
        attributes = {k: state.attributes[k] for k in ATTRIBUTES if k in state.attributes}
        if door := door_kind(state.domain, state.attributes):
            attributes["door"] = door
            if sensor := self.sensors.get(state.entity_id):
                now = self.hass.states.get(sensor)
                attributes["door_state"] = {"on": "open", "off": "closed"}.get(now.state if now else "", "unknown")
        return {"entity_id": state.entity_id, "state": state.state, "attributes": attributes}

    def home(self, owner: str | User) -> dict:
        """Return everything one watch shows."""
        areas = ar.async_get(self.hass)
        rooms: dict[str, dict] = {}
        entities = []
        for state in self.hass.states.async_all():
            if not self.visible(owner, state):
                continue
            entities.append(self.export(state))
            area_id = self.area_of(state.entity_id)
            if area_id and (area := areas.async_get_area(area_id)):
                room = rooms.setdefault(area_id, {"id": area_id, "name": area.name, "entities": []})
                room["entities"].append(state.entity_id)
        if isinstance(owner, str):
            child = self.children[owner]
            who = {"kind": "child", "admin": False, **{k: child[k] for k in ("name", "color", "favourites")}}
        else:
            who = {"kind": "grownup", "admin": owner.is_admin, "name": owner.name or "", "color": "teal", "favourites": []}
        return {
            "type": "home", **who, "entities": entities,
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
        self.hass.bus.async_fire(
            f"{DOMAIN}_child_action",
            {"child": child["name"], "entity_id": state.entity_id, "service": service},
        )
        await self.hass.services.async_call(
            state.domain, service, {**data, "entity_id": state.entity_id}, blocking=True
        )

    async def ask(self, child_id: str, text: object) -> str:
        """Understand a few plain commands, limited to this child's devices.

        Home Assistant's own Assist is not used: it would act on any device.
        """
        if not isinstance(text, str) or len(text) > 200:
            raise Problem("I didn't catch that.")
        child = self.children[child_id]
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
        if target.domain in ("lock", "climate") or door_kind(target.domain, target.attributes):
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
        for state in self.hass.states.async_all():
            if self._offered(state):
                area = self.area_of(state.entity_id)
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
        new = {**old, **{k: body[k] for k in ("name", "color", "rooms", "devices", "favourites") if k in body}}
        texts = lambda v: isinstance(v, list) and len(v) <= 500 and all(isinstance(x, str) for x in v)
        if not (
            isinstance(new["name"], str) and 0 < len(new["name"].strip()) <= 24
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
        await self.hass.services.async_call(
            domain, service, {**data, "entity_id": state.entity_id}, blocking=True, context=Context(user_id=user.id)
        )
