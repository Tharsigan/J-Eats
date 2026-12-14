"""Joe 2.0 settings, read from the app config when set there, else from the environment.

They live here rather than in config.py so Joe 2.0 stays independent of other work on
config.py. Every value has a free-tier-safe default; see docs/joe/JOE-IMPLEMENTATION-ROADMAP.md.

    GEMINI_FALLBACK_MODEL        tried once when the main model answers 429 or 404 (empty: none)
    AI_GEMINI_RPM                Gemini calls per minute, whole platform (free tier Flash-Lite ~15)
    AI_GEMINI_RPD                Gemini calls per Pacific day, whole platform
    AI_GEMINI_COOLDOWN_SECONDS   pause after Google answers 429
    AI_ROUTER_ENABLED            answer common questions without Gemini
    AI_CACHE_SECONDS             cache for knowledge-only answers (0: off)
    AI_ACTION_TTL_MINUTES        how long an unconfirmed action stays valid
    AI_VOICE_ENABLED             voice input in Joe's message box (speech to editable text)
    AI_VOICE_MAX_SECONDS         longest recording
    AI_VOICE_MAX_BYTES           largest upload (60 s of browser Opus/AAC is about 0.5 MB)
    AI_VOICE_PER_10MIN, AI_VOICE_PER_DAY   recordings per user
    AI_TRANSCRIBE_MODEL          Google's speech model for the "transcribe" provider
    AI_TRANSCRIBE_PROVIDER       transcribe | gemini, for English and Auto
    AI_TRANSCRIBE_TAMIL_PROVIDER transcribe | gemini, for Tamil (transcribe: best in the 14 Dec 2026 real-audio check)
    AI_TRANSCRIBE_FALLBACK       try the other provider once when the first fails or hears nothing
"""
from __future__ import annotations

import os

from flask import current_app

DEFAULTS: dict[str, object] = {
    "GEMINI_FALLBACK_MODEL": "",
    "AI_GEMINI_RPM": 10,
    "AI_GEMINI_RPD": 900,
    "AI_GEMINI_COOLDOWN_SECONDS": 30,
    "AI_ROUTER_ENABLED": True,
    "AI_CACHE_SECONDS": 600,
    "AI_ACTION_TTL_MINUTES": 10,
    "AI_VOICE_ENABLED": True,
    "AI_VOICE_MAX_SECONDS": 60,
    "AI_VOICE_MAX_BYTES": 2_000_000,
    "AI_VOICE_PER_10MIN": 15,
    "AI_VOICE_PER_DAY": 80,
    "AI_TRANSCRIBE_MODEL": "gemini-transcribe-1",
    "AI_TRANSCRIBE_PROVIDER": "transcribe",
    "AI_TRANSCRIBE_TAMIL_PROVIDER": "transcribe",
    "AI_TRANSCRIBE_FALLBACK": True,
}


def _cast(name: str, raw):
    default = DEFAULTS[name]
    if isinstance(default, bool):
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default
    return str(raw).strip()


def get(name: str):
    """The setting: app.config first (tests, instance config), then the environment, then the default."""
    cfg = current_app.config
    if name in cfg:
        return _cast(name, cfg[name])
    raw = os.getenv(name)
    return DEFAULTS[name] if raw is None or raw == "" else _cast(name, raw)
