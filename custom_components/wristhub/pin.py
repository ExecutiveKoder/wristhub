"""The PIN for alarms, and the limit on guessing it.

An alarm that asks for a PIN in Home Assistant checks its own. WristHub only keeps one for
alarms that never ask, and stores just a salted, slow hash of it.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import secrets
import time

from homeassistant.core import HomeAssistant

from .const import Problem

FREE_TRIES = 5
FIRST_WAIT = 300
LONGEST_WAIT = 86400


def _hash(pin: str, salt: str) -> str:
    return hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32).hex()


class AlarmPin:
    """One PIN for the home, with wrong tries counted for each person."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start without a PIN."""
        self.hass = hass
        self.saved: dict[str, str] | None = None
        # person -> wrong tries in a row, and when they may try again
        self.wrong: dict[str, tuple[int, float]] = {}
        # One check at a time, so many at once can't get past the limit.
        self._lock = asyncio.Lock()

    async def set(self, pin: object) -> None:
        """Save a new PIN, or remove it with an empty one."""
        if pin == "":
            self.saved = None
        elif isinstance(pin, str) and re.fullmatch(r"[0-9]{4,8}", pin):
            salt = secrets.token_hex(16)
            self.saved = {"salt": salt, "hash": await self.hass.async_add_executor_job(_hash, pin, salt)}
        else:
            raise Problem("Use 4 to 8 numbers.")
        self.wrong.clear()

    async def check(self, person: str, pin: object) -> None:
        """Raise unless this is the right PIN."""
        if not isinstance(pin, str) or not pin:
            raise Problem("Enter your alarm PIN.")
        async with self._lock:
            saved = self.saved
            self.wait_over(person)
            if saved and hmac.compare_digest(
                await self.hass.async_add_executor_job(_hash, pin[:16], saved["salt"]), saved["hash"]
            ):
                self.wrong.pop(person, None)
                return
            count, wait = self.count_wrong(person)
        if wait:
            raise Problem(f"Too many wrong tries. Try again in {_minutes(wait)}.")
        tries = FREE_TRIES - count
        raise Problem(f"Wrong PIN. {tries} {'try' if tries == 1 else 'tries'} left.")

    def wait_over(self, person: str) -> None:
        """Raise while this person is locked out."""
        if (left := self.wrong.get(person, (0, 0.0))[1] - time.monotonic()) > 0:
            raise Problem(f"Too many wrong tries. Try again in {_minutes(left)}.")

    def count_wrong(self, person: str) -> tuple[int, float]:
        """Count a wrong try. Returns how many, and how long they must wait now."""
        count = self.wrong.get(person, (0, 0.0))[0] + 1
        wait = min(FIRST_WAIT * 3 ** (count - FREE_TRIES), LONGEST_WAIT) if count >= FREE_TRIES else 0
        self.wrong[person] = (count, time.monotonic() + wait)
        return count, wait

    def panel_turn(self) -> asyncio.Lock:
        """One PIN at a time goes to the panel too."""
        return self._lock


def _minutes(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    return f"{minutes} minute{'' if minutes == 1 else 's'}" if minutes < 90 else f"{round(minutes / 60)} hours"
