"""Joe voice input: speech to editable text (POST /api/ai/transcribe).

The browser records a short clip and sends it here; the text goes back into
Joe's message box, where the user reads it, edits it and presses Send. Nothing
is ever sent to Joe from here, and the audio is never stored: it stays in memory
for the length of the request (no temporary files, no Files API upload).

Two providers, both on the existing Gemini key and the same call meter as chat
(quota.claim_call), chosen per language by settings:

* "transcribe": Google's dedicated speech model (AI_TRANSCRIBE_MODEL, default
  gemini-transcribe-1, Interactions API), with a J-Eats vocabulary (food and
  canteen names). Tamil is not on its published language list (Dec 2026), so
  it is not the default for Tamil until evals/run_voice_eval.py shows it works.
* "gemini": the chat model (GEMINI_MODEL) asked to write down exactly what was
  said, in the language and script it was said in, never translated.

If the first provider fails (not an auth or quota problem) or hears nothing,
the other one is tried once (AI_TRANSCRIBE_FALLBACK).

Tests replace `_provider_override` with a fake and never call Google.
"""
from __future__ import annotations

import base64
import logging
import re
import time
from datetime import timedelta

from flask import current_app

from common import utcnow
from db import query

from . import control, quota, settings, usage
from .errors import AssistantError, AssistantLimited, AssistantUnavailable
from .gemini_client import GeminiError, _classify, sdk_available

log = logging.getLogger("jeats.assistant")

LANGUAGES = ("auto", "en", "ta")
# Browser recorders: Chrome/Firefox/Edge give webm or ogg (Opus), Safari gives mp4 (AAC).
MIME_TYPES = {
    "audio/webm": "audio/webm", "audio/ogg": "audio/ogg", "audio/mp4": "audio/m4a", "audio/m4a": "audio/m4a",
    "audio/x-m4a": "audio/m4a", "audio/aac": "audio/aac", "audio/mpeg": "audio/mpeg", "audio/mp3": "audio/mp3",
    "audio/wav": "audio/wav", "audio/x-wav": "audio/wav", "audio/wave": "audio/wav", "audio/flac": "audio/flac",
}
NO_SPEECH = "[[NO_SPEECH]]"
TAMIL = re.compile(r"[஀-௿]")
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")

PROMPT = (
    "Write down exactly what is said in this audio clip. It is a customer speaking to J-Eats, a campus food "
    "ordering app in Sri Lanka, in English, Tamil, or both mixed.\n"
    "- Keep every word in the language it was spoken in. Never translate.\n"
    "- Tamil words go in Tamil script, never in English letters. English words (food names, order, wallet, "
    "balance, canteen names) go in English letters, even inside a Tamil sentence. For example: "
    "\"எனக்கு ஒரு chicken kottu வேணும்\", \"என்னோட order எப்போ வரும்?\".\n"
    "- Add natural punctuation. Write amounts and numbers in digits, exactly the number spoken (\"Rs. 250\").\n"
    "- Output only the words spoken: no quotes, labels, notes or descriptions of sounds.\n"
    f"- If nobody speaks, output exactly {NO_SPEECH}\n"
)

# Tests set this to a callable(provider, audio, mime, language, vocabulary) -> str.
_provider_override = None
_vocab_cache: dict = {"at": 0.0, "words": []}


# ---------------------------------------------------------------- settings
def max_bytes() -> int:
    return int(settings.get("AI_VOICE_MAX_BYTES"))


def max_seconds() -> int:
    return int(settings.get("AI_VOICE_MAX_SECONDS"))


def voice_enabled() -> bool:
    return bool(settings.get("AI_VOICE_ENABLED")) and control.enabled()


def status() -> dict:
    return {"enabled": voice_enabled(), "maxSeconds": max_seconds(), "languages": list(LANGUAGES)}


# ---------------------------------------------------------------- checks
def _sniff(audio: bytes) -> bool:
    """The bytes start like an audio container (WebM/Matroska, Ogg, MP4/M4A, WAV, MP3, FLAC, AAC)."""
    head = audio[:12]
    return (head.startswith(b"\x1a\x45\xdf\xa3") or head.startswith(b"OggS") or head[4:8] == b"ftyp"
            or (head.startswith(b"RIFF") and head[8:12] == b"WAVE") or head.startswith(b"ID3")
            or head.startswith(b"fLaC") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0))


def validate(audio: bytes, mime: str, language: str, duration_ms) -> tuple[str, str]:
    """-> (mime for Gemini, language). Raises AssistantError with a message the user can act on."""
    base = (mime or "").split(";")[0].strip().lower()
    if base not in MIME_TYPES:
        raise AssistantError("That audio format isn't supported. Please try recording again.",
                             code="unsupported_audio", status=415)
    if language not in LANGUAGES:
        raise AssistantError("Choose English, Tamil or Auto.", code="bad_language")
    if not audio:
        raise AssistantError("The recording was empty. Hold the mic a moment longer and try again.",
                             code="empty_audio")
    if len(audio) > max_bytes():
        raise AssistantError(f"That recording is too long. Keep it under {max_seconds()} seconds.",
                             code="audio_too_large", status=413)
    try:
        ms = int(duration_ms) if duration_ms not in (None, "") else None
    except (TypeError, ValueError):
        ms = None
    if ms is not None and ms > (max_seconds() + 2) * 1000:
        raise AssistantError(f"That recording is too long. Keep it under {max_seconds()} seconds.",
                             code="audio_too_long", status=413)
    if (ms is not None and ms < 400) or len(audio) < 1000:
        raise AssistantError("That was too short to understand. Try again and speak a little longer.",
                             code="audio_too_short")
    if not _sniff(audio):
        raise AssistantError("That file doesn't look like a recording. Please try again.",
                             code="unsupported_audio", status=415)
    return MIME_TYPES[base], language


def _rate_limit(user_id: str) -> None:
    if not current_app.config.get("RATE_LIMITS_ENABLED", True):
        return
    now = utcnow()
    ten = usage._ten_minute_window(now)
    day, day_left = usage._local_day()
    for scope, window, limit, left in (
            (f"voice10m:{user_id}", ten, settings.get("AI_VOICE_PER_10MIN"),
             int((ten + timedelta(minutes=10) - now).total_seconds()) + 1),
            (f"voiceday:{user_id}", day, settings.get("AI_VOICE_PER_DAY"), day_left)):
        if not usage._claim(scope, window, int(limit)):
            minutes = max(1, (left + 59) // 60)
            raise AssistantLimited(f"You've used voice a lot just now. Type instead, or try again in "
                                   f"{minutes} minute{'s' if minutes != 1 else ''}.",
                                   code="voice_limit", retry_after=left)


# ---------------------------------------------------------------- vocabulary
def vocabulary() -> list[str]:
    """Food and canteen names plus J-Eats words, so the models spell them the way the menu does."""
    if time.monotonic() - _vocab_cache["at"] < 600 and _vocab_cache["words"]:
        return _vocab_cache["words"]
    words = ["J-Eats", "Joe", "Japura", "pre-order", "wallet", "kottu", "rice and curry", "string hoppers",
             "Rs."]
    try:
        words += [r["name"] for r in query("SELECT name FROM vendors ORDER BY name LIMIT 20")]
        words += [r["name"] for r in query("SELECT DISTINCT name FROM menu_items WHERE available = TRUE "
                                           "ORDER BY name LIMIT 70")]
    except Exception:  # noqa: BLE001 - vocabulary is a hint; transcription works without it
        pass
    out = list(dict.fromkeys(w.strip() for w in words if w and w.strip()))[:100]
    _vocab_cache.update(at=time.monotonic(), words=out)
    return out


# ---------------------------------------------------------------- providers
def _client(beta: bool = False):
    """The same key and timeout as chat. `beta`: the transcription model and the Interactions API are served
    on v1beta only (the SDK's default is v1, which answers 404 "model not found" for them)."""
    from google import genai
    from google.genai import types

    cfg = current_app.config
    opts = types.HttpOptions(timeout=int(cfg["AI_TIMEOUT_SECONDS"] * 1000), **({"api_version": "v1beta"} if beta else {}))
    return genai.Client(api_key=cfg["GEMINI_API_KEY"], http_options=opts), types


def _language_codes(language: str) -> list[str]:
    return {"en": ["en-IN", "en-US"], "ta": ["ta-IN"], "auto": []}[language]


def _call_transcribe_model(audio: bytes, mime: str, language: str, vocab: list[str]) -> str:
    client, _ = _client(beta=True)
    cfg = {"mode": "verbatim", "language_codes": _language_codes(language)}
    if vocab:
        cfg["custom_vocabulary"] = vocab
    res = client.interactions.create(
        model=settings.get("AI_TRANSCRIBE_MODEL"),
        input=[{"type": "audio", "data": base64.b64encode(audio).decode(), "mime_type": mime}],
        generation_config={"transcription_config": cfg},
    )
    return str(getattr(res, "output_text", "") or "")


def _call_gemini(audio: bytes, mime: str, language: str, vocab: list[str]) -> str:
    client, types = _client()
    hint = {"en": "The speaker chose English.", "ta": "The speaker chose Tamil (they may mix in English words).",
            "auto": ""}[language]
    text = PROMPT + (f"{hint}\n" if hint else "") + ("Names that may come up: " + ", ".join(vocab[:80]) if vocab else "")
    res = client.models.generate_content(
        model=current_app.config["GEMINI_MODEL"],
        contents=[types.Content(role="user", parts=[types.Part.from_bytes(data=audio, mime_type=mime),
                                                    types.Part(text=text)])],
        config=types.GenerateContentConfig(temperature=0, max_output_tokens=600),
    )
    return str(getattr(res, "text", "") or "")


def _run(provider: str, audio: bytes, mime: str, language: str, vocab: list[str]) -> str:
    if _provider_override is not None:
        return _provider_override(provider, audio, mime, language, vocab)
    try:
        fn = _call_transcribe_model if provider == "transcribe" else _call_gemini
        return fn(audio, mime, language, vocab)
    except GeminiError:
        raise
    except Exception as exc:  # noqa: BLE001 - every SDK failure becomes a GeminiError without its message
        raise _classify(exc) from None


def _clean(text: str) -> str:
    text = (text or "").strip().strip('"').strip()
    text = re.sub(r"^(transcript(ion)?|text)\s*:\s*", "", text, flags=re.I)
    return " ".join(text.split())[:1000]


def detected_language(text: str) -> str:
    """ta, en or mixed, from the script of the words (never from a translation)."""
    tamil = bool(TAMIL.search(text))
    latin = bool(LATIN_WORD.search(text))
    return "mixed" if tamil and latin else "ta" if tamil else "en"


def providers_for(language: str) -> list[str]:
    first = settings.get("AI_TRANSCRIBE_TAMIL_PROVIDER" if language == "ta" else "AI_TRANSCRIBE_PROVIDER")
    first = first if first in ("transcribe", "gemini") else "gemini"
    order = [first]
    if settings.get("AI_TRANSCRIBE_FALLBACK"):
        order.append("gemini" if first == "transcribe" else "transcribe")
    return order


# ---------------------------------------------------------------- entry point
def transcribe(user: dict, audio: bytes, mime: str, language: str = "auto", duration_ms=None) -> dict:
    if not voice_enabled():
        raise AssistantUnavailable("Voice input isn't available right now. Please type your message.",
                                   code="voice_off")
    if _provider_override is None and not sdk_available():
        raise AssistantUnavailable("Voice input isn't available right now. Please type your message.",
                                   code="voice_off")
    gem_mime, language = validate(audio, mime, language, duration_ms)
    _rate_limit(user["id"])
    vocab = vocabulary()
    started = time.monotonic()
    last: GeminiError | None = None
    heard_nothing = False
    for provider in providers_for(language):
        try:
            quota.claim_call()
        except quota.QuotaExhausted as exc:
            raise AssistantLimited("Voice is busy right now. Please type your message, or try again shortly.",
                                   code="voice_quota", retry_after=exc.retry_after) from None
        try:
            text = _clean(_run(provider, audio, gem_mime, language, vocab))
        except GeminiError as err:
            last = err
            if err.code == "rate_limited":
                quota.start_cooldown()
            log.warning("Joe voice: %s failed (%s)", provider, err.code)
            if err.code in ("auth", "rate_limited"):
                break  # the other provider uses the same key and quota
            continue
        if not text or NO_SPEECH in text:
            heard_nothing = True
            continue
        return {"text": text, "language": detected_language(text), "requestedLanguage": language,
                "provider": provider, "ms": int((time.monotonic() - started) * 1000)}
    if heard_nothing and last is None:
        raise AssistantError("I couldn't hear any words. Check your mic and try again.", code="no_speech", status=422)
    if last and last.code == "rate_limited":
        raise AssistantLimited("Voice is busy right now. Please type your message, or try again shortly.",
                               code="voice_quota", retry_after=int(settings.get("AI_GEMINI_COOLDOWN_SECONDS")))
    if last and last.code == "timeout":
        raise AssistantUnavailable("Transcription took too long. Please try again.", code="voice_timeout")
    raise AssistantUnavailable("I couldn't turn that into text. Please try again or type your message.",
                               code="voice_failed")
