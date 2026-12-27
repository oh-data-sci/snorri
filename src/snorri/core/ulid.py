"""minimal ulid generator (crockford base32) for event ids.

a ulid is 26 characters: 48 bits of millisecond timestamp then 80 bits of
randomness, encoded big-endian in base32 (crocketford). ids are sortable by
creation time; within one millisecond the random part is incremented so ids
stay monotonically increasing in this process.
"""

from __future__ import annotations

import os
import re
import threading
import time

ULID_PATTERN = r"^[0-9A-HJKMNP-TV-Z]{26}$"
_LENGTH = 26
_ENCODING = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_MAX_RANDOM = (1 << 80) - 1

_lock = threading.Lock()
_last_ms = -1
_last_random = 0


def _encode(value: int) -> str:
    chars: list[str] = []
    for _ in range(_LENGTH):
        chars.append(_ENCODING[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid() -> str:
    """return a new, sortable, unique event id."""
    global _last_ms, _last_random  # noqa: PLW0603
    with _lock:
        ms = time.time_ns() // 1_000_000
        if ms <= _last_ms:
            _last_random += 1
            if _last_random > _MAX_RANDOM:  # pragma: no cover - would take ~2^80 ids in one ms
                raise OverflowError("ulid randomness exhausted within one millisecond")
        else:
            _last_ms = ms
            _last_random = int.from_bytes(os.urandom(10), "big")
        return _encode((_last_ms << 80) | _last_random)


def is_ulid(candidate: str) -> bool:
    """true if *candidate* has the shape of a ulid."""
    return len(candidate) == _LENGTH and re.fullmatch(ULID_PATTERN, candidate) is not None
