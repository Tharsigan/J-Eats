"""A small cache for answers that depend only on the J-Eats help text.

Safe to share between users because such an answer uses no personal data: only an answer whose
tools were all `search_help`, with no cards, given as the first message of a conversation (so no
earlier context shaped it), is stored. The key is (role, normalized question); the knowledge index
version is part of it, so editing the help files empties it. Per process, AI_CACHE_SECONDS long.

It saves Gemini calls for the questions everyone asks ("how do refunds work?").
"""
from __future__ import annotations

import re
import threading
import time

from . import knowledge, settings

_lock = threading.Lock()
_store: dict[tuple, tuple[float, dict]] = {}
MAX_ENTRIES = 500


def _key(role: str, text: str) -> tuple:
    norm = " ".join(re.findall(r"\w+", text.lower()))
    return role, norm, knowledge.version()


def get(role: str, text: str) -> dict | None:
    ttl = int(settings.get("AI_CACHE_SECONDS"))
    if ttl <= 0:
        return None
    k = _key(role, text)
    with _lock:
        hit = _store.get(k)
        if hit and time.monotonic() - hit[0] < ttl:
            return dict(hit[1])
        _store.pop(k, None)
    return None


def put(role: str, text: str, value: dict) -> None:
    if int(settings.get("AI_CACHE_SECONDS")) <= 0:
        return
    with _lock:
        if len(_store) >= MAX_ENTRIES:
            _store.pop(next(iter(_store)))
        _store[_key(role, text)] = (time.monotonic(), dict(value))


def clear() -> None:
    with _lock:
        _store.clear()
