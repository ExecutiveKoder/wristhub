"""Pairing a watch without passwords, safe against quantum computers.

1. The watch commits to a random number and a fresh ML-KEM-768 key, without showing them.
2. The server answers with its own random number and fresh ML-KEM-768 key.
3. The watch reveals its half. Both work out the same 6 digits from everything above.
4. Each side seals a secret to the other's key. Together they make this watch's secret.
5. A grown-up types the digits shown on the watch into Home Assistant.

Anyone in between has to use keys of their own, which changes the digits, and the
commitment stops them from picking keys that happen to match. The secret itself is never
sent, and none of this relies on the certificate's signature.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from cryptography.hazmat.primitives.asymmetric import mlkem

from .sealed import derive

LIFETIME = 600
MAX_STARTS = 6
MAX_WRONG = 5


def transcript(fingerprint: bytes, watch: bytes, server: bytes, watch_key: bytes, server_key: bytes) -> bytes:
    """Return the hash of everything both sides must agree on."""
    return hashlib.sha256(b"wristhub-pair-2" + fingerprint + watch + server + watch_key + server_key).digest()


def digits(agreed: bytes) -> str:
    """Return the code to compare."""
    return f"{int.from_bytes(agreed[:8]) % 10**6:06d}"


def _hex(value: object, length: int) -> bytes | None:
    if not isinstance(value, str) or len(value) != length * 2:
        return None
    try:
        return bytes.fromhex(value)
    except ValueError:
        return None


class Pairing:
    """Watches waiting to be approved. Kept in memory only."""

    def __init__(self, fingerprint: bytes) -> None:
        """Remember this server's certificate."""
        self._fingerprint = fingerprint
        self._waiting: dict[str, dict] = {}
        self._starts: list[float] = []
        self._wrong = 0

    def _clean(self) -> None:
        now = time.monotonic()
        self._waiting = {i: w for i, w in self._waiting.items() if w["until"] > now}
        self._starts = [t for t in self._starts if t > now - LIFETIME]

    def start(self, commitment: object) -> dict | None:
        """Steps 1 and 2. None means too many attempts."""
        self._clean()
        if (commit := _hex(commitment, 32)) is None or len(self._starts) >= MAX_STARTS:
            return None
        self._starts.append(time.monotonic())
        pair_id, nonce, key = secrets.token_urlsafe(24), secrets.token_bytes(32), mlkem.MLKEM768PrivateKey.generate()
        self._waiting[pair_id] = {
            "commitment": commit, "nonce": nonce, "key": key, "code": None, "secret": None,
            "approved": False, "until": time.monotonic() + LIFETIME,
        }
        return {"id": pair_id, "nonce": nonce.hex(), "key": key.public_key().public_bytes_raw().hex()}

    def reveal(self, body: dict) -> dict | None:
        """Steps 3 and 4."""
        self._clean()
        pair_id = body.get("id")
        waiting = self._waiting.get(pair_id) if isinstance(pair_id, str) else None
        if waiting is None or waiting["code"] is not None:
            return None
        nonce, key, sealed = _hex(body.get("nonce"), 32), _hex(body.get("key"), 1184), _hex(body.get("sealed"), 1088)
        if nonce is None or key is None or sealed is None or not hmac.compare_digest(
            hashlib.sha256(nonce + key).digest(), waiting["commitment"]
        ):
            del self._waiting[pair_id]
            return None
        try:
            to_watch, answer = mlkem.MLKEM768PublicKey.from_public_bytes(key).encapsulate()
        except ValueError:
            del self._waiting[pair_id]
            return None
        to_server = waiting["key"].decapsulate(sealed)
        agreed = transcript(
            self._fingerprint, nonce, waiting["nonce"], key, waiting["key"].public_key().public_bytes_raw()
        )
        waiting["secret"] = derive(to_watch + to_server, agreed, "pair")
        waiting["code"] = digits(agreed)
        waiting["key"] = None
        return {"sealed": answer.hex()}

    def approve(self, code: object) -> bytes | None:
        """Step 5. Return the secret of the watch showing this code.

        Too many wrong codes cancel everything.
        """
        self._clean()
        clean = "".join(c for c in code if c in "0123456789") if isinstance(code, str) else ""
        matches = [w for w in self._waiting.values() if w["code"] == clean and not w["approved"]]
        if len(clean) == 6 and len(matches) == 1:
            self._wrong = 0
            matches[0]["approved"] = True
            return matches[0].pop("secret")
        self._wrong += 1
        if self._wrong >= MAX_WRONG:
            self._waiting.clear()
            self._wrong = 0
        return None

    def ready(self, pair_id: object) -> bool | None:
        """Return whether the watch was approved. None when unknown."""
        self._clean()
        waiting = self._waiting.get(pair_id) if isinstance(pair_id, str) else None
        if waiting is None or waiting["code"] is None:
            return None
        if waiting["approved"]:
            del self._waiting[pair_id]
            return True
        return False
