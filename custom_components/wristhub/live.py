"""Live camera pictures, small enough for a watch.

Home Assistant's own ffmpeg reads the camera's stream on the home network and keeps only
the newest picture. Watches ask for the next one, so a slow watch skips pictures instead
of falling behind. Reading stops soon after the last watch looks away.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)

FPS = 10
MAX_CAMERAS = 3
# Without a request for this long, nobody is watching.
IDLE_SECONDS = 10
# The first picture can take a few seconds, as the stream starts at a full one.
SILENCE_SECONDS = 15
QUICK_SECONDS = 8
RETRY_SECONDS = 20
WAIT_SECONDS = 1.5
MAX_PICTURE = 2_000_000
_END = b"\xff\xd9"


class _Reader:
    """Keeps the newest picture of one camera."""

    def __init__(self) -> None:
        self.number = 0
        self.sent = 0
        self.watched = 0.0
        self.picture = b""
        self.at = 0.0
        self.wanted = time.monotonic()
        self.retry = 0.0
        self.task: asyncio.Task | None = None
        self.new = asyncio.Event()

    def put(self, picture: bytes) -> None:
        self.number += 1
        self.picture = picture
        self.at = time.monotonic()
        self.new.set()
        self.new = asyncio.Event()


class Live:
    """All cameras being watched now."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start with none."""
        self.hass = hass
        self._readers: dict[str, _Reader] = {}
        # How the last live view of each camera went. Kept in memory only.
        self.report: dict[str, str] = {}

    async def picture(self, camera: str, after: float) -> tuple[bytes, int] | None:
        """Return a picture newer than the last one this watch got.

        None means there is no live video, or not yet. A still picture is sent instead.
        """
        reader = self.warm(camera)
        if reader is None or reader.number == 0:
            return None
        if reader.number == after or time.monotonic() - reader.at > 1:
            try:
                async with asyncio.timeout(WAIT_SECONDS):
                    await reader.new.wait()
            except TimeoutError:
                return None
        reader.sent += 1
        reader.watched = reader.watched or time.monotonic()
        return reader.picture, reader.number

    def warm(self, camera: str) -> _Reader | None:
        """Start reading a camera, or keep it going. A ring does this before anyone looks."""
        now = time.monotonic()
        reader = self._readers.get(camera)
        if reader is None:
            if sum(r.task is not None for r in self._readers.values()) >= MAX_CAMERAS:
                return None
            reader = self._readers[camera] = _Reader()
        reader.wanted = now
        if reader.task is None:
            if now < reader.retry:
                return None
            reader.task = self.hass.async_create_background_task(self._read(camera, reader), f"wristhub live {camera}")
        return reader

    def close(self) -> None:
        """Stop reading every camera."""
        for reader in self._readers.values():
            if reader.task:
                reader.task.cancel()
        self._readers.clear()

    def _smallest(self, camera: str) -> str:
        """Return the same camera's smallest stream. Unpacking a 4K one can be too much work."""
        registry = er.async_get(self.hass)
        entry = registry.async_get(camera)
        if entry is None or entry.device_id is None:
            return camera

        def size(entity_id: str) -> int:
            state = self.hass.states.get(entity_id)
            if state is None or state.state == "unavailable":
                return 9_999
            if isinstance(width := state.attributes.get("width"), int):
                return width if width >= 440 else 9_998
            return next((n for word, n in (("low", 640), ("medium", 1280), ("high", 2560)) if f"{word}_res" in entity_id), 5_000)

        family = [
            e.entity_id for e in er.async_entries_for_device(registry, entry.device_id)
            if e.entity_id.startswith("camera.") and e.platform == entry.platform
            and ("package" in e.entity_id) == ("package" in camera)
        ]
        best = min(family, key=size, default=camera)
        # Different cameras can share a device. Only names that differ by size are the same one.
        plain = lambda e: re.sub(r"_?(low|medium|high)_resolution(_channel)?", "", e)  # noqa: E731
        return best if plain(best) == plain(camera) and size(best) < size(camera) else camera

    async def _read(self, camera: str, reader: _Reader) -> None:
        from homeassistant.components.camera import async_get_stream_source  # noqa: PLC0415

        began = time.monotonic()
        first = 0.0
        smallest = self._smallest(camera)
        try:
            # The quick way barely studies the stream before starting. A few cameras need longer.
            for source_camera, quick in dict.fromkeys(((smallest, True), (camera, True), (camera, False))):
                if not (source := await async_get_stream_source(self.hass, source_camera)):
                    continue
                first = await self._pump(source, quick, reader)
                if first:
                    return
        except (TimeoutError, HomeAssistantError, OSError) as err:
            # The address can hold a password, so it's never logged.
            _LOGGER.info("No live video from %s (%s), using still pictures", camera, type(err).__name__)
        finally:
            self.report[camera] = _report(reader, began, first, smallest)
            reader.task = None
            reader.number = reader.sent = 0
            reader.watched = 0.0
            reader.picture = b""
            if time.monotonic() - reader.wanted > IDLE_SECONDS:
                self._readers.pop(camera, None)
            else:
                # A stream that worked and then dropped is worth trying again at once.
                reader.retry = time.monotonic() + (1 if first else RETRY_SECONDS)

    async def _pump(self, source: str, quick: bool, reader: _Reader) -> float:
        """Read one stream to its end. Returns when its first picture came, or 0 for none."""
        first = 0.0
        process = await asyncio.create_subprocess_exec(
            *_command(self.hass, source, quick),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            waste = b""
            while True:
                try:
                    async with asyncio.timeout(QUICK_SECONDS if quick and not first else SILENCE_SECONDS):
                        data = await process.stdout.read(65536)
                except TimeoutError:
                    return first
                if not data or time.monotonic() - reader.wanted > IDLE_SECONDS:
                    return first
                *pictures, waste = (waste + data).split(_END)
                if pictures:
                    first = first or time.monotonic()
                    reader.put(pictures[-1] + _END)
                if len(waste) > MAX_PICTURE:
                    return first
        finally:
            if process.returncode is None:
                process.kill()
            await process.wait()


def _report(reader: _Reader, began: float, first: float, smallest: str) -> str:
    """Say in plain words how the last live view went, for the WristHub page."""
    if not first:
        return "No live video last time, only still pictures"
    made = reader.number / max(reader.at - first, 1)
    sent = reader.sent / max(reader.wanted - reader.watched, 1) if reader.watched else 0
    size = next((w for w in ("low", "medium", "high") if f"{w}_res" in smallest), "")
    return (
        f"Last live view{f' ({size} resolution)' if size else ''}: started in {first - began:.1f} s, "
        f"{made:.0f} pictures a second here, {sent:.0f} on the watch"
    )


def _command(hass: HomeAssistant, source: str, quick: bool) -> list[str]:
    try:
        from homeassistant.components.ffmpeg import get_ffmpeg_manager  # noqa: PLC0415

        binary = get_ffmpeg_manager(hass).binary
    except (ImportError, ValueError):
        binary = "ffmpeg"
    study = ["-probesize", "200000", "-analyzeduration", "200000"] if quick else []
    rtsp = ["-rtsp_transport", "tcp"] if source.startswith(("rtsp://", "rtsps://")) else []
    return [
        binary, "-hide_banner", "-loglevel", "quiet", "-nostdin", "-threads", "2",
        "-fflags", "nobuffer", "-flags", "low_delay", *study, *rtsp, "-i", source, "-an", "-sn",
        "-vf", f"fps={FPS},scale=440:440:force_original_aspect_ratio=decrease:force_divisible_by=2",
        "-c:v", "mjpeg", "-q:v", "6", "-threads", "1", "-f", "image2pipe", "pipe:1",
    ]
