"""A voice message from a watch, played in the rooms of the house.

It's the person's own voice. Nothing is turned into text and nothing leaves the house: the
watch sends it sealed, this server keeps it in memory for a moment, and Music Assistant
fetches it from here at an address nobody can guess.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from pathlib import Path
import secrets
import tempfile
from typing import TYPE_CHECKING

from aiohttp import web

from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .const import DOMAIN, Problem
from .music import SOURCE, _list, room_name

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)
# 20 seconds of speech is far less than this.
MAX_BYTES = 600_000
MAX_SECONDS = 21
CONVERT_SECONDS = 15
# Long enough for a slow speaker to start and finish.
PLAY_SECONDS = 90


class Announcer:
    """Takes one message at a time."""

    def __init__(self, manager: Manager) -> None:
        """Nothing is kept between messages."""
        self.manager = manager
        self.hass = manager.hass
        self.ready: dict[str, bytes] = {}
        self._task: asyncio.Task | None = None

    def close(self) -> None:
        """Forget everything."""
        self.ready.clear()

    async def _convert(self, sound: bytes) -> bytes:
        """Turn the recording into an MP3 of an even loudness, and refuse anything that isn't one."""
        from homeassistant.components.ffmpeg import get_ffmpeg_manager  # noqa: PLC0415

        try:
            binary = get_ffmpeg_manager(self.hass).binary
        except (KeyError, ValueError):
            binary = "ffmpeg"

        def save() -> tempfile.TemporaryDirectory:
            folder = tempfile.TemporaryDirectory(prefix="wristhub-")
            (Path(folder.name) / "in.m4a").write_bytes(sound)
            return folder

        folder = await self.hass.async_add_executor_job(save)
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                binary, "-nostdin", "-loglevel", "error", "-protocol_whitelist", "file", "-f", "mov",
                "-i", str(Path(folder.name) / "in.m4a"), "-vn", "-sn", "-dn", "-map", "0:a:0", "-t", str(MAX_SECONDS),
                "-af", "highpass=f=90,loudnorm=I=-14:TP=-1.5:LRA=7", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                "-map_metadata", "-1", "-f", "mp3", "pipe:1",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            async with asyncio.timeout(CONVERT_SECONDS):
                out, _ = await process.communicate()
        except (OSError, TimeoutError) as err:
            _LOGGER.warning("A recording couldn't be prepared: %s", type(err).__name__)
            out = b""
        finally:
            if process and process.returncode is None:
                process.kill()
                await process.wait()
            await self.hass.async_add_executor_job(folder.cleanup)
        if process is None or process.returncode != 0 or len(out) < 1000:
            raise Problem("I couldn't use that recording. Try again.")
        return out

    def _groups(self, rooms: list[str]) -> list[dict]:
        """Return the groups that have to come apart, so their rooms speak at the same time.

        Music Assistant takes a single room out of its group and back by itself. For two rooms
        of one group it would do that one after the other.
        """
        music, groups = self.manager.music, {}
        for room in rooms:
            members = music.group(room)
            if len(members) > 1:
                groups.setdefault(members[0], {"members": members, "count": 0})["count"] += 1
        return [
            {"lead": lead, "members": g["members"], "playing": self.hass.states.get(lead).state == "playing"}
            for lead, g in groups.items() if g["count"] > 1
        ]

    async def say(self, owner: str | User, body: dict) -> dict:
        """Play a recording in the chosen rooms. Without a choice, in every room they may use."""
        if not self.manager.may_announce(owner):
            raise Problem("Announcements are off for this watch. A grown-up can turn them on in Home Assistant.")
        music = self.manager.music
        mine = music.rooms(owner)
        wanted = body.get("rooms")
        if wanted is not None and not (isinstance(wanted, list) and all(isinstance(r, str) for r in wanted)):
            raise Problem("That request isn't valid.")
        rooms = [r for r in mine if not wanted or r in wanted]
        if not rooms:
            raise Problem("No music rooms are switched on for this watch.")
        if not self.hass.services.has_service(SOURCE, "play_announcement"):
            raise Problem("Music Assistant isn't running.")
        for room in rooms:
            members = music.group(room)
            felt = members[0] == room or sum(r in members for r in rooms) > 1
            if felt and any(m not in mine for m in members) and self.hass.states.get(members[0]).state == "playing":
                raise Problem("Someone else is playing music there.")
        if self._task and not self._task.done():
            raise Problem("Another announcement is still playing.")
        sound = body.get("sound")
        if not isinstance(sound, str) or not 0 < len(sound) <= MAX_BYTES * 4 // 3 + 4:
            raise Problem("That recording is too long.")
        try:
            sound = base64.b64decode(sound, validate=True)
        except (binascii.Error, ValueError) as err:
            raise Problem("That request isn't valid.") from err
        try:
            base = get_url(self.hass, allow_external=False, allow_cloud=False)
        except NoURLAvailableError as err:
            raise Problem("Home Assistant doesn't know its own address. Set it under Settings, System, Network.") from err

        context = None if isinstance(owner, str) else Context(user_id=owner.id)

        async def work() -> None:
            name = secrets.token_urlsafe(32)
            self.ready[name] = await self._convert(sound)
            try:
                await self._play(rooms, f"{base}/api/wristhub/say/{name}.mp3", context)
            finally:
                self.ready.pop(name, None)

        # Playing takes as long as the message. The watch only waits to hear that it started well.
        self._task = self.hass.async_create_task(work())
        done, _ = await asyncio.wait({self._task}, timeout=4)
        if done and (err := self._task.exception()):
            if isinstance(err, Problem):
                raise err
            _LOGGER.warning("An announcement didn't play: %s", err)
            raise Problem("The speakers didn't take the message. Try again.") from err
        self._task.add_done_callback(self._finished)
        where = "everywhere" if len(rooms) == len(mine) > 1 else "in " + _list([room_name(mine[r]) for r in rooms])
        return {"answer": f"Playing {where}."}

    @staticmethod
    def _finished(task: asyncio.Task) -> None:
        if not task.cancelled() and (err := task.exception()):
            _LOGGER.warning("An announcement didn't finish: %s", err)

    async def _play(self, rooms: list[str], url: str, context: Context | None) -> None:
        music = self.manager.music
        groups = self._groups(rooms)
        try:
            for group in groups:
                if group["playing"]:
                    await music._call("media_pause", group["lead"], context)  # noqa: SLF001
                await music._call("unjoin", group["lead"], context)  # noqa: SLF001
                await music._settle(lambda g=group: all(len(music.group(m)) == 1 for m in g["members"]))  # noqa: SLF001
            async with asyncio.timeout(PLAY_SECONDS):
                results = await asyncio.gather(
                    *(music._call("play_announcement", r, context, {"url": url, "use_pre_announce": True}, SOURCE) for r in rooms),  # noqa: SLF001
                    return_exceptions=True,
                )
            failed = [(r, e) for r, e in zip(rooms, results, strict=True) if isinstance(e, Exception)]
            for room, err in failed:
                _LOGGER.warning("An announcement didn't play on %s: %s", room, err)
            if len(failed) == len(rooms):
                raise failed[0][1]
        finally:
            # Whatever happened, the rooms and their music go back to how they were.
            for group in groups:
                try:
                    others = [m for m in group["members"] if m != group["lead"]]
                    await music._call("join", group["lead"], context, {"group_members": others})  # noqa: SLF001
                    if group["playing"]:
                        await music._call("media_play", group["lead"], context)  # noqa: SLF001
                except HomeAssistantError as err:
                    _LOGGER.warning("The rooms didn't go back together: %s", err)


class SayView(HomeAssistantView):
    """Where Music Assistant picks up a message while it plays."""

    url = "/api/wristhub/say/{name}"
    name = "api:wristhub:say"
    requires_auth = False

    async def get(self, request: web.Request, name: str) -> web.Response:
        """Return the sound, but only for the address made for it."""
        hass: HomeAssistant = request.app[KEY_HASS]
        manager = hass.data.get(DOMAIN)
        sound = manager.announcer.ready.get(name.removesuffix(".mp3")) if manager else None
        if sound is None:
            raise web.HTTPNotFound
        return web.Response(body=sound, content_type="audio/mpeg", headers={"Cache-Control": "no-store"})
