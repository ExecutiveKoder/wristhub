"""Music in several rooms at once, through Music Assistant's own Home Assistant integration.

Nobody can play in a room they weren't given, or stop the music in one.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING

from homeassistant.auth.models import User
from homeassistant.core import Context, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .const import Problem

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)
SOURCE = "music_assistant"
KINDS = ("playlist", "radio")
MOST = 100
_LOUDER = 0.1
_EVERYWHERE = re.compile(
    r"\b(?:(?:in|on|to) )?(?:all (?:of )?(?:the )?(?:rooms|speakers)|every room|everywhere|(?:the )?whole house)\b"
)
_ANYTHING = {"", "music", "some music", "the music", "something", "a song", "songs", "some songs"}
# What people say -> what it does. The whole sentence has to fit, so "stop the fan" isn't music.
_MUSIC = r"(?: (?:the |this |my )?(?:music|song|track|playlist|radio))"
_COMMANDS = (
    (re.compile(rf"(?:pause|stop){_MUSIC}|pause|turn off the music|turn the music off"), "pause"),
    (re.compile(rf"(?:resume|continue|unpause){_MUSIC}?"), "resume"),
    (re.compile(rf"(?:next|skip){_MUSIC}?|skip (?:this )?one"), "next"),
    (re.compile(rf"(?:previous|last){_MUSIC}|go back a song"), "previous"),
    (re.compile(r"(?:turn (?:the )?(?:music|volume) up|turn up (?:the )?(?:music|volume)|(?:music )?louder)"), "louder"),
    (re.compile(r"(?:turn (?:the )?(?:music|volume) down|turn down (?:the )?(?:music|volume)|(?:music )?(?:quieter|softer))"), "quieter"),
)


def room_name(state: State) -> str:
    """Kitchen Speakers is just Kitchen here."""
    return re.sub(r"\s+(?:speakers?|music)$", "", state.name, flags=re.IGNORECASE).strip() or state.name


class Music:
    """Finds the speakers, groups them and plays."""

    def __init__(self, manager: Manager) -> None:
        """Settings come from the WristHub page."""
        self.manager = manager
        self.hass = manager.hass
        # speaker -> whether it's used for music. Missing means decide by its name.
        self.chosen: dict[str, bool] = {}
        # What "play music" plays when nothing is waiting: {"id": ..., "name": ...}
        self.usual: dict | None = None

    def found(self) -> list[State]:
        """Return every player Music Assistant gave to Home Assistant."""
        registry = er.async_get(self.hass)
        return [
            s for s in self.hass.states.async_all("media_player")
            if (e := registry.async_get(s.entity_id)) and e.platform == SOURCE and e.hidden_by is None
        ]

    def uses(self, state: State) -> bool:
        """Televisions and the like are off until somebody switches them on."""
        return self.chosen.get(state.entity_id, "speaker" in state.name.casefold())

    def is_room(self, entity_id: str) -> bool:
        """Return whether this is one of the music rooms."""
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None or entry.platform != SOURCE or not entity_id.startswith("media_player."):
            return False
        state = self.hass.states.get(entity_id)
        return state is not None and entry.hidden_by is None and self.uses(state)

    def rooms(self, owner: str | User) -> dict[str, State]:
        """Return the rooms this person may play in."""
        return {
            s.entity_id: s for s in sorted(self.found(), key=lambda s: s.name.casefold())
            if self.uses(s) and s.state != "unavailable" and self.manager.visible(owner, s)
        }

    def group(self, entity_id: str) -> list[str]:
        """Return the rooms playing together with this one, itself included. The first leads."""
        state = self.hass.states.get(entity_id)
        members = state.attributes.get("group_members") if state else None
        return list(members) if members and entity_id in members else [entity_id]

    def export(self, owner: str | User, state: State) -> dict:
        """Return the extras a watch needs to show a room."""
        mine = self.rooms(owner)
        return {
            "music_room": room_name(state),
            "with": [m for m in self.group(state.entity_id) if m in mine and m != state.entity_id],
        }

    async def _call(self, service: str, entity_id: str, context: Context | None, data: dict | None = None, domain: str = "media_player") -> None:
        await self.hass.services.async_call(domain, service, {**(data or {}), "entity_id": entity_id}, blocking=True, context=context)

    def _entry(self) -> str:
        entries = self.hass.config_entries.async_loaded_entries(SOURCE)
        if not entries:
            raise Problem("Music Assistant isn't running.")
        return entries[0].entry_id

    async def library(self) -> list[dict]:
        """Return playlists and radio stations, favourites first."""
        entry, found = self._entry(), []
        for kind in KINDS:
            try:
                answer = await self.hass.services.async_call(
                    SOURCE, "get_library", {"config_entry_id": entry, "media_type": kind, "limit": MOST, "order_by": "name"},
                    blocking=True, return_response=True,
                )
            except HomeAssistantError as err:
                _LOGGER.warning("Music Assistant didn't return its %s list: %s", kind, err)
                continue
            found += [
                {"id": i["uri"], "name": i["name"], "kind": kind, "favourite": bool(i.get("favorite"))}
                for i in answer.get("items", [])
            ]
        return sorted(found, key=lambda i: (not i["favourite"], KINDS.index(i["kind"]), i["name"].casefold()))

    async def arrange(self, owner: str | User, wanted: list[str], context: Context | None) -> str:
        """Make exactly these rooms play together and return the one that leads."""
        mine = self.rooms(owner)
        wanted = [r for r in dict.fromkeys(wanted) if r in mine]
        if not wanted:
            raise Problem("Choose a room first.")
        # A room that's already leading keeps doing so, so its music carries on.
        now = {r: self.group(r) for r in wanted}
        leaders = [r for r in wanted if now[r][0] == r]
        lead = next((r for r in leaders if self.hass.states.get(r).state == "playing"), None) or next(iter(leaders), wanted[0])
        if any(m not in mine for r in leaders for m in now[r]):
            # Taking its leader away, or changing its song, would be felt in a room that isn't theirs.
            raise Problem("Someone else is playing music there.")
        if now[lead][0] != lead:
            await self._call("unjoin", lead, context)
            await self._settle(lambda: self.group(lead) == [lead])
        for room in [m for m in self.group(lead) if m not in wanted]:
            await self._call("unjoin", room, context)
        missing = [r for r in wanted if r not in self.group(lead)]
        if missing:
            await self._call("join", lead, context, {"group_members": missing})
        return lead

    async def _hand_over(self, owner: str | User, wanted: list[str], context: Context | None) -> None:
        """Keep the music going when the room that leads is the one being taken out."""
        mine = self.rooms(owner)
        wanted = [r for r in wanted if r in mine]
        for room in wanted:
            old = self.group(room)
            if old[0] in wanted or any(m not in mine for m in old) or mine[old[0]].state not in ("playing", "paused"):
                continue
            playing = mine[old[0]].state == "playing"
            await self._call("unjoin", room, context)
            await self._settle(lambda: self.group(room) == [room])
            await self._call("transfer_queue", room, context, {"source_player": old[0], "auto_play": playing}, SOURCE)
            await self._settle(lambda: self.hass.states.get(room).state == mine[old[0]].state)
            return

    async def _settle(self, done) -> None:
        for _ in range(20):
            if done():
                return
            await asyncio.sleep(0.1)

    async def play(self, owner: str | User, wanted: list[str], what: str | None, kind: str | None, context: Context | None) -> str:
        """Play something in these rooms. With nothing named, carry on or play the usual."""
        lead = await self.arrange(owner, wanted, context)
        if what is None:
            state = self.hass.states.get(lead)
            if state.state == "playing":
                return "It's already playing."
            if state.state == "paused":
                await self._call("media_play", lead, context)
                return "Carrying on."
            usual = self.usual or next(iter(await self.library()), None)
            if usual is None:
                raise Problem("Say what to play, or add a playlist in Music Assistant.")
            what, kind, name = usual["id"], usual.get("kind"), usual["name"]
        else:
            name = what
        data = {"media_id": what, "enqueue": "replace"}
        if kind in KINDS:
            data["media_type"] = kind
        try:
            await self._call("play_media", lead, context, data, SOURCE)
        except HomeAssistantError as err:
            _LOGGER.warning("Music didn't start: %s", err)
            raise Problem("I couldn't play that." if what != name else f"I couldn't play {name}.") from err
        return f"Playing {name}."

    def _busy(self, owner: str | User, wanted: list[str] | None = None) -> list[str]:
        """Return the rooms a command without a room is about: the ones with music in them."""
        mine = self.rooms(owner)
        picked = [r for r in wanted or mine if r in mine]
        for state in ("playing", "paused"):
            if busy := [r for r in picked if mine[r].state == state]:
                return busy
        return []

    async def control(self, owner: str | User, action: str, wanted: list[str] | None, context: Context | None) -> str:
        """Pause, skip and so on, once per group of rooms."""
        busy = self._busy(owner, wanted)
        if not busy:
            raise Problem("Nothing is playing.")
        if action in ("louder", "quieter"):
            await self.volume(owner, busy, None, _LOUDER if action == "louder" else -_LOUDER, context)
            return "Louder." if action == "louder" else "Quieter."
        service, said = {
            "pause": ("media_pause", "Paused."), "resume": ("media_play", "Carrying on."),
            "next": ("media_next_track", "Next song."), "previous": ("media_previous_track", "Going back."),
        }[action]
        mine = self.rooms(owner)
        leads = {self.group(r)[0] if self.group(r)[0] in mine else r for r in busy}
        if any(m not in mine for lead in leads for m in self.group(lead)):
            raise Problem("Someone else is playing music there.")
        for lead in leads:
            await self._call(service, lead, context)
        return said

    async def volume(self, owner: str | User, wanted: list[str], level: float | None, by: float, context: Context | None) -> None:
        """Move every room by the same amount, so a quiet room stays the quiet one."""
        mine = self.rooms(owner)
        now = {r: mine[r].attributes.get("volume_level") for r in wanted if r in mine}
        now = {r: v for r, v in now.items() if isinstance(v, (int, float))}
        if not now:
            raise Problem("That room's volume can't be changed.")
        if level is not None:
            by = level - sum(now.values()) / len(now)
        for room, old in now.items():
            new = round(min(1.0, max(0.0, old + by)), 2)
            if new != round(old, 2):
                await self._call("volume_set", room, context, {"volume_level": new})

    async def request(self, owner: str | User, body: dict) -> dict:
        """Do what a watch's Music screen asks."""
        context = None if isinstance(owner, str) else Context(user_id=owner.id)
        rooms, what, kind, level = body.get("rooms"), body.get("what"), body.get("kind"), body.get("level")
        if rooms is not None and not (isinstance(rooms, list) and len(rooms) <= 50 and all(isinstance(r, str) for r in rooms)):
            raise Problem("That request isn't valid.")
        if what is not None and not (isinstance(what, str) and 0 < len(what) <= 500):
            raise Problem("That request isn't valid.")
        match body.get("action"):
            case "library":
                if not self.rooms(owner):
                    raise Problem("No music rooms are switched on for this watch.")
                return {"items": await self.library()}
            case "play" if rooms == ["all"]:
                return {"answer": await self.play(owner, list(self.rooms(owner)), what, kind, context)}
            case "play" if rooms:
                return {"answer": await self.play(owner, rooms, what, kind, context)}
            case "rooms" if rooms:
                await self._hand_over(owner, rooms, context)
                await self.arrange(owner, rooms, context)
                return {"ok": True}
            case "volume" if rooms and isinstance(level, (int, float)) and not isinstance(level, bool) and 0 <= level <= 1:
                await self.volume(owner, rooms, float(level), 0, context)
                return {"ok": True}
            case "pause" | "resume" | "next" | "previous" as action:
                return {"answer": await self.control(owner, action, rooms, context)}
        raise Problem("That request isn't valid.")

    # Spoken

    def _spoken_rooms(self, owner: str | User, text: str) -> tuple[list[str] | None, str]:
        """Take the rooms out of a sentence. None means no room was named."""
        mine = self.rooms(owner)
        if _EVERYWHERE.search(text):
            return list(mine), " ".join(_EVERYWHERE.sub(" ", text).split())
        names = sorted(((room_name(s).casefold(), r) for r, s in mine.items()), key=lambda n: -len(n[0]))
        # Only what follows the last "in" or "on" that is nothing but rooms: "play songs in the key of life in kitchen".
        for found in reversed(list(re.finditer(r"\b(?:in|on) ", text))):
            rest, rooms = text[found.end():], []
            for name, room in names:
                new = re.sub(rf"\b{re.escape(name)}(?: speakers?)?\b", " ", rest)
                if new != rest:
                    rooms.append(room)
                    rest = new
            if rooms and not set(rest.split()) - {"and", "the", "my", "rooms", "room", "in", "on", "plus"}:
                spoken = text[found.end():]
                place = {r: spoken.find(room_name(mine[r]).casefold()) for r in rooms}
                return sorted(rooms, key=place.get), text[:found.start()].strip()
            if rooms:
                # Some of it is a room and some isn't. Better to ask than play in the wrong place.
                raise Problem("I don't know one of those rooms. You can use " + _list([room_name(s) for s in mine.values()]) + ".")
            others = (room_name(s).casefold() for s in self.found() if s.entity_id not in mine)
            if any(re.search(rf"\b{re.escape(name)}\b", rest) for name in others):
                raise Problem("You can't play music there.")
        if re.match(r"play (?:some |the )?music (?:in|on) ", text):
            raise Problem("I don't know that room. You can use " + _list([room_name(s) for s in mine.values()]) + ".")
        return None, text

    async def say(self, owner: str | User, text: str) -> str | None:
        """Carry out a spoken request, or return None if it isn't about music."""
        if not (mine := self.rooms(owner)):
            return None
        said = " ".join(re.sub(r"[^\w\s'&-]", " ", text.casefold()).split())
        said = re.sub(r"^(?:please|can you|could you|hey|ok) ", "", said).removesuffix(" please")
        context = None if isinstance(owner, str) else Context(user_id=owner.id)
        if said.startswith("play"):
            rooms, rest = self._spoken_rooms(owner, said)
            what = rest.removeprefix("play").strip()
            what = None if what in _ANYTHING else what
            if rooms is None:
                # No room named: where the music already is, or the only room there is.
                rooms = self._busy(owner) or (list(mine) if len(mine) == 1 else [])
                if not rooms:
                    return "In which room? You can also say everywhere."
            kind = None
            if what:
                wanted = re.sub(r"^(?:my|the|some) | (?:playlist|station|radio)$", "", what)
                match = next((i for i in await self.library() if i["name"].casefold() in (what, wanted)), None)
                if match:
                    lead = await self.play(owner, rooms, match["id"], match["kind"], context)
                    answer = f"Playing {match['name']}" if lead else ""
                else:
                    await self.play(owner, rooms, what, kind, context)
                    answer = f"Playing {what}"
            else:
                answer = (await self.play(owner, rooms, None, None, context)).rstrip(".")
            where = "everywhere" if len(rooms) == len(mine) > 1 else "in " + _list([room_name(mine[r]) for r in rooms])
            return f"{answer}, {where}."
        try:
            rooms, rest = self._spoken_rooms(owner, said)
        except Problem:
            return None
        action = next((a for pattern, a in _COMMANDS if pattern.fullmatch(rest)), None)
        return await self.control(owner, action, rooms, context) if action else None

    # The WristHub page

    async def page(self) -> dict:
        """Return what the WristHub page shows."""
        players = [{"id": s.entity_id, "name": s.name, "on": self.uses(s)} for s in self.found()]
        try:
            playlists = await self.library() if players else []
        except Problem:
            playlists = []
        return {"players": sorted(players, key=lambda p: p["name"].casefold()), "playlists": playlists, "usual": self.usual}

    async def change(self, body: dict) -> None:
        """Save which speakers are used, or the usual playlist."""
        if "player" in body:
            player, on = body["player"], body.get("on")
            if player not in {s.entity_id for s in self.found()} or not isinstance(on, bool):
                raise Problem("That speaker no longer exists.")
            self.chosen[player] = on
        elif body.get("usual") in ("", None):
            self.usual = None
        else:
            self.usual = next((i for i in await self.library() if i["id"] == body["usual"]), None)
            if self.usual is None:
                raise Problem("That playlist no longer exists.")


def _list(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else "none"

