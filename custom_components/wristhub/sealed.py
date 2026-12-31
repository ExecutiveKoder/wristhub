"""The second lock: every message is sealed with a secret only this watch and server have.

It sits inside the https connection and doesn't trust it, so a forged certificate
gains nothing. Only AES-256-GCM, HKDF and SHA-256 are used, which are considered safe
against quantum computers. The Swift half is Shared/Sealed.swift.

Request   key id (16) | message id (16) | nonce (12) | AES-GCM(request key, JSON)
Reply     nonce (12) | AES-GCM(reply key, flag (1) + JSON), flag 1 = deflated
Event     AES-GCM(event key, nonce = counter, flag + JSON), as base64
Reply and event keys are derived from the message id, so each belongs to one request.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

EPOCH_SECONDS = 600


def derive(secret: bytes, salt: bytes, info: str, length: int = 32) -> bytes:
    """HKDF-SHA256."""
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=b"wristhub " + info.encode()).derive(secret)


def _pack(message: bytes) -> bytes:
    if len(message) < 1000:
        return b"\0" + message
    squeeze = zlib.compressobj(6, zlib.DEFLATED, -15)
    return b"\1" + squeeze.compress(message) + squeeze.flush()


class Exchange:
    """One request that was opened successfully, and the only way to answer it."""

    def __init__(self, secret: bytes, key_id: bytes, message_id: bytes, body: dict) -> None:
        """Derive the keys for the answer."""
        self.key_id = key_id
        self.message_id = message_id
        self.body = body
        self._reply = AESGCM(derive(secret, message_id, "reply"))
        self._event = AESGCM(derive(secret, message_id, "event"))
        self._count = 0

    def reply(self, message: dict | bytes) -> bytes:
        """Seal the answer. Random nonces, because a refused repeat is answered again."""
        data = message if isinstance(message, bytes) else json.dumps(message).encode()
        nonce = secrets.token_bytes(12)
        return nonce + self._reply.encrypt(nonce, _pack(data), None)

    def event(self, message: bytes) -> bytes:
        """Seal one live update. The counter shows the watch if any were dropped or moved."""
        nonce = self._count.to_bytes(12)
        self._count += 1
        return base64.b64encode(self._event.encrypt(nonce, _pack(message), None))


def open_request(data: bytes, secret_for) -> Exchange | None:
    """Return the opened request, or None if it isn't from a known watch."""
    if len(data) < 60:
        return None
    key_id, message_id, nonce, sealed = data[:16], data[16:32], data[32:44], data[44:]
    if (secret := secret_for(key_id)) is None:
        return None
    try:
        plain = AESGCM(derive(secret, b"", "request")).decrypt(nonce, sealed, key_id + message_id)
        body = json.loads(plain)
    except (InvalidTag, ValueError):
        return None
    return Exchange(secret, key_id, message_id, body) if isinstance(body, dict) else None


class Freshness:
    """Makes sure a recorded request can't be played again, without relying on clocks.

    Requests name the current epoch, a random value that changes every 10 minutes and at
    each start. Message ids are remembered for as long as their epoch is accepted.
    """

    def __init__(self) -> None:
        """Start the first epoch."""
        self._epochs: list[tuple[str, set[bytes]]] = [(secrets.token_hex(16), set())]
        self._until = time.monotonic() + EPOCH_SECONDS

    @property
    def epoch(self) -> str:
        """Return the current epoch."""
        if time.monotonic() > self._until:
            self._epochs = [(secrets.token_hex(16), set()), self._epochs[0]]
            self._until = time.monotonic() + EPOCH_SECONDS
        return self._epochs[0][0]

    def check(self, epoch: object, message_id: bytes) -> dict | None:
        """Return None the first time, or the refusal to send.

        A repeat and an old epoch get different answers: a watch may only try again
        when its request certainly wasn't carried out.
        """
        current = self.epoch
        for name, seen in self._epochs:
            if name == epoch:
                if message_id in seen:
                    return {"repeat": True}
                seen.add(message_id)
                return None
        return {"epoch": current}
