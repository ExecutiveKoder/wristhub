"""Alerts for watches whose app is closed.

Only Apple can wake a closed app, so this is the one thing that leaves the house, and
only once an administrator has added their own Apple key. The words are sealed with a
secret that only this server and that one watch have. Apple sees which watch to wake,
when, and whether it's urgent. It can't see what happened.

Alert   nonce (12) | AES-GCM(alert key, JSON), tied to the watch's key id. The Swift
half is Alerts/NotificationService.swift.
"""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
import re
import secrets
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import jwt

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.ssl import SSL_ALPN_HTTP11_HTTP2

from .sealed import derive

_LOGGER = logging.getLogger(__name__)
HOSTS = {"development": "https://api.sandbox.push.apple.com", "production": "https://api.push.apple.com"}
# Apple wants a pass reused for at least 20 minutes and refuses one older than an hour.
PASS_SECONDS = 2400
# An alert that can't be delivered within this time is dropped.
KEEP_SECONDS = 3600
GONE = {"BadDeviceToken", "Unregistered", "ExpiredToken", "DeviceTokenNotForTopic"}


def valid_token(token: object, kind: object) -> bool:
    """Check what a watch sent before storing it."""
    return isinstance(token, str) and re.fullmatch(r"[0-9a-f]{64,200}", token) is not None and kind in HOSTS


def seal_alert(secret: bytes, message: dict) -> str:
    """Lock an alert so only one watch can read it."""
    nonce = secrets.token_bytes(12)
    key_id = derive(secret, b"", "key id", 16)
    return base64.b64encode(
        nonce + AESGCM(derive(secret, b"", "alert")).encrypt(nonce, json.dumps(message).encode(), key_id)
    ).decode()


class Push:
    """Talks to Apple, and to nobody else."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Nothing is sent until there is a key."""
        self.hass = hass
        self._file = Path(hass.config.path(".storage", "wristhub_push.json"))
        self._key: dict | None = None
        self._pass = ("", 0.0)
        self._client = None
        # Shown on the WristHub page.
        self.report = ""

    async def load(self) -> None:
        """Read the Apple key, if there is one."""
        self._key = await self.hass.async_add_executor_job(self._read)
        self._pass = ("", 0.0)

    def _read(self) -> dict | None:
        try:
            key = json.loads(self._file.read_text())
            if not all(isinstance(key.get(k), str) and key[k] for k in ("key", "key_id", "team", "topic")):
                raise ValueError("something is missing")
            jwt.encode({}, key["key"], algorithm="ES256")
        except FileNotFoundError:
            return None
        except Exception as err:  # noqa: BLE001
            # The error's own text could quote the file, so only its type is logged.
            _LOGGER.error("The Apple key for alerts can't be used (%s)", type(err).__name__)
            self.report = "The Apple key can't be used. Run the setup command again."
            return None
        return key

    @property
    def ready(self) -> bool:
        """Return whether alerts can be sent at all."""
        return self._key is not None

    def _bearer(self) -> str:
        token, made = self._pass
        if time.time() - made > PASS_SECONDS:
            made = time.time()
            token = jwt.encode(
                {"iss": self._key["team"], "iat": int(made)}, self._key["key"],
                algorithm="ES256", headers={"kid": self._key["key_id"]},
            )
            self._pass = (token, made)
        return token

    async def send(self, watch: dict, message: dict, *, urgent: bool, group: str) -> bool | None:
        """Send one alert. Returns None if Apple says this watch can't be reached any more."""
        if not self.ready:
            return False
        if self._client is None:
            from homeassistant.helpers.httpx_client import get_async_client  # noqa: PLC0415

            self._client = get_async_client(self.hass, alpn_protocols=SSL_ALPN_HTTP11_HTTP2)
        body = {
            "aps": {
                # What shows if the watch can't open the sealed part.
                "alert": {"title": "WristHub", "body": "Something at home needs you."},
                "sound": "default",
                "mutable-content": 1,
                "interruption-level": "time-sensitive" if urgent else "active",
            },
            "sealed": seal_alert(base64.b64decode(watch["secret"]), {**message, "time": int(time.time())}),
        }
        push = watch["push"]
        why = "Apple couldn't be reached"
        for _ in range(2):
            try:
                answer = await self._client.post(
                    f"{HOSTS[push['kind']]}/3/device/{push['token']}",
                    content=json.dumps(body).encode(),
                    headers={
                        "authorization": f"bearer {self._bearer()}", "apns-topic": self._key["topic"],
                        "apns-push-type": "alert", "apns-priority": "10",
                        "apns-expiration": str(int(time.time()) + KEEP_SECONDS), "apns-collapse-id": group,
                    },
                    timeout=15,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Apple couldn't be reached: %s", type(err).__name__)
                continue
            now = dt_util.now().strftime("%H:%M")
            if answer.status_code == 200:
                self.report = f"Last alert sent at {now}."
                return True
            try:
                why = str(answer.json().get("reason"))
            except ValueError:
                why = f"error {answer.status_code}"
            if why in GONE:
                self.report = f"A watch couldn't be reached at {now}. Open WristHub on it once."
                return None
            if why == "ExpiredProviderToken":
                self._pass = ("", 0.0)
            elif answer.status_code < 500:
                break
        self.report = f"The last alert wasn't sent: {why}."
        _LOGGER.warning("An alert wasn't sent: %s", why)
        return False
