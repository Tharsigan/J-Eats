"""The one place Joe talks to Google's Gemini API (the `google-genai` SDK).

Everything else in assistant/ uses the small interface below, so tests swap in
a scripted fake (tests/conftest.py `fake_gemini`) and never call Google.

    session = start_session(system=..., history=[("user", "hi"), ("model", "Hello")],
                            tools=[{name, description, parameters}, ...])
    turn = session.send_user("What's cheap?", allowed=["search_menu", "answer"])
    turn = session.send_tool_results([{"id": ..., "name": ..., "result": {...}}], allowed=[...])

A `Turn` has `calls` (function calls the model asked for), `usage` and
`blocked`. Joe always runs in function-calling mode ANY: the model must call a
tool every turn, and finishes by calling `answer`.

The SDK is imported on first use, so a missing or broken install turns Joe
off instead of stopping the API. Errors become `GeminiError` with a short code;
the SDK's own message (which can echo the prompt) is never kept.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from flask import current_app

log = logging.getLogger("jeats.assistant")

# The SDK and its HTTP client must never log request or response bodies.
for _name in ("google_genai", "google.genai", "httpx", "httpcore", "httpx2"):
    logging.getLogger(_name).setLevel(logging.WARNING)

RETRY_DELAY_S = 1.5
BLOCK_REASONS = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION"}


class GeminiError(Exception):
    """A failed Gemini call. `code` is one of: timeout, rate_limited, server, bad_request, auth, sdk, unknown."""

    def __init__(self, code: str, status: int | None = None):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass
class Call:
    id: str | None
    name: str
    args: dict


@dataclass
class Turn:
    calls: list[Call] = field(default_factory=list)
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    blocked: bool = False


# Tests replace this with a factory that returns a fake session.
_session_factory = None


def sdk_available() -> bool:
    try:
        import google.genai  # noqa: F401
    except Exception:  # noqa: BLE001 - any import problem means Joe is off
        return False
    return True


def start_session(*, system: str, history: list[tuple[str, str]], tools: list[dict]):
    if _session_factory is not None:
        return _session_factory(system=system, history=history, tools=tools)
    return _RealSession(system=system, history=history, tools=tools)


def _classify(exc: Exception) -> GeminiError:
    """Map an SDK or network error to a GeminiError, keeping only the status code."""
    status = getattr(exc, "code", None)
    if not isinstance(status, int):
        status = None
    name = type(exc).__name__.lower()
    if "timeout" in name or "timedout" in name:
        return GeminiError("timeout")
    if status == 429:
        return GeminiError("rate_limited", status)
    if status in (401, 403):
        return GeminiError("auth", status)
    if status is not None and status >= 500:
        return GeminiError("server", status)
    if status is not None and status >= 400:
        return GeminiError("bad_request", status)
    return GeminiError("unknown", status)


class _RealSession:
    def __init__(self, *, system: str, history: list[tuple[str, str]], tools: list[dict]):
        from google import genai
        from google.genai import types

        cfg = current_app.config
        self.types = types
        self.model = cfg["GEMINI_MODEL"]
        from . import settings
        self.fallback = settings.get("GEMINI_FALLBACK_MODEL") or None
        self.max_tokens = cfg["AI_MAX_OUTPUT_TOKENS"]
        self.system = system
        self.client = genai.Client(
            api_key=cfg["GEMINI_API_KEY"],  # explicit: the SDK would otherwise prefer GOOGLE_API_KEY
            http_options=types.HttpOptions(timeout=int(cfg["AI_TIMEOUT_SECONDS"] * 1000)),
        )
        self.tools = [types.Tool(function_declarations=[types.FunctionDeclaration(**t) for t in tools])]
        self.contents = [
            types.Content(role=role, parts=[types.Part(text=text)]) for role, text in history if text
        ]

    def _call(self, allowed: list[str]) -> Turn:
        types = self.types
        config = types.GenerateContentConfig(
            system_instruction=self.system,
            tools=self.tools,
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode="ANY", allowed_function_names=allowed)
            ),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            max_output_tokens=self.max_tokens,
            temperature=0.2,
        )
        resp = None
        for attempt in (1, 2):
            try:
                resp = self.client.models.generate_content(model=self.model, contents=self.contents, config=config)
                break
            except Exception as exc:  # noqa: BLE001 - every failure becomes a GeminiError without its message
                err = _classify(exc)
                # Google's "model is busy" 5xx are usually gone a moment later: one retry with backoff, no more.
                if attempt == 1 and err.code == "server":
                    time.sleep(RETRY_DELAY_S)
                    continue
                # Out of quota (429) or the model id was retired (404): the fallback model has its own
                # free-tier quota. One try, then the caller falls back to the deterministic router.
                if attempt == 1 and self.fallback and self.model != self.fallback and (
                        err.code == "rate_limited" or err.status == 404):
                    log.warning("Joe: %s answered %s, trying the fallback model", self.model, err.status)
                    self.model = self.fallback
                    continue
                raise err from None
        turn = Turn()
        usage = getattr(resp, "usage_metadata", None)
        if usage:
            turn.input_tokens = int(usage.prompt_token_count or 0)
            turn.output_tokens = int(usage.candidates_token_count or 0) + int(getattr(usage, "thoughts_token_count", 0) or 0)
        feedback = getattr(resp, "prompt_feedback", None)
        cand = resp.candidates[0] if getattr(resp, "candidates", None) else None
        reason = str(getattr(getattr(cand, "finish_reason", None), "value", "") or "")
        if (feedback and getattr(feedback, "block_reason", None)) or cand is None or reason in BLOCK_REASONS:
            turn.blocked = True
            return turn
        if cand.content:
            self.contents.append(cand.content)  # kept whole: it carries thought signatures
        for fc in resp.function_calls or []:
            turn.calls.append(Call(id=fc.id, name=fc.name or "", args=dict(fc.args or {})))
        parts = (cand.content.parts if cand.content else None) or []
        turn.text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
        return turn

    def send_user(self, text: str, allowed: list[str]) -> Turn:
        self.contents.append(self.types.Content(role="user", parts=[self.types.Part(text=text)]))
        return self._call(allowed)

    def send_tool_results(self, results: list[dict], allowed: list[str]) -> Turn:
        parts = [
            self.types.Part.from_function_response(name=r["name"], response={"result": r["result"]}, id=r.get("id"))
            for r in results
        ]
        self.contents.append(self.types.Content(role="user", parts=parts))
        return self._call(allowed)
