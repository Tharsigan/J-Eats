"""Joe voice input: POST /api/ai/transcribe turns a short recording into editable text.

Google is never called here (the `fake_voice` fixture stands in for both providers). Real English and
Tamil checks are run by hand with evals/run_voice_eval.py and a real key.
"""
import io

import pytest
from conftest import joe_ready

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 4000      # starts like a browser WebM/Opus recording
MP4 = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 4000  # Safari's AAC in MP4


@pytest.fixture
def fake_voice(monkeypatch, fake_gemini):
    from assistant import transcribe

    class Fake:
        calls = []
        replies = {}  # provider -> text or exception

        def __call__(self, provider, audio, mime, language, vocab):
            self.calls.append({"provider": provider, "mime": mime, "language": language, "bytes": len(audio),
                               "vocab": vocab})
            r = self.replies.get(provider, "")
            if isinstance(r, Exception):
                raise r
            return r

    fake = Fake()
    fake.calls, fake.replies = [], {}
    monkeypatch.setattr(transcribe, "_provider_override", fake)
    transcribe._vocab_cache.update(at=0.0, words=[])
    return fake


def _send(client, headers, audio=WEBM, mime="audio/webm;codecs=opus", language="auto", duration="3200", **extra):
    data = {"audio": (io.BytesIO(audio), "clip.webm", mime), "language": language, "durationMs": duration, **extra}
    return client.post("/api/ai/transcribe", data=data, headers=headers, content_type="multipart/form-data")


def test_english_recording_comes_back_as_text_and_is_never_sent_to_joe(client, customer_headers, fake_voice, sql):
    joe_ready(client, customer_headers)
    fake_voice.replies["transcribe"] = "What can I eat under 500 rupees?"
    before = sql("SELECT COUNT(*) AS n FROM ai_messages")[0]["n"]
    res = _send(client, customer_headers, language="en")
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["text"] == "What can I eat under 500 rupees?" and body["language"] == "en"
    assert body["provider"] == "transcribe" and body["requestedLanguage"] == "en"
    assert sql("SELECT COUNT(*) AS n FROM ai_messages")[0]["n"] == before  # nothing reaches the chat
    assert fake_voice.calls[0]["mime"] == "audio/webm"
    assert any("Central Canteen" in v for v in fake_voice.calls[0]["vocab"])  # menu words as a hint


def test_tamil_goes_to_the_tamil_provider_and_stays_in_tamil(client, customer_headers, fake_voice):
    joe_ready(client, customer_headers)
    spoken = "எனக்கு 100 ரூபாய்க்குள் ஒரு நல்ல lunch recommend பண்ணுங்க."
    fake_voice.replies["gemini"] = spoken
    body = _send(client, customer_headers, language="ta").get_json()
    assert body["text"] == spoken  # never translated
    assert body["language"] == "mixed" and body["provider"] == "gemini"
    assert fake_voice.calls[0]["provider"] == "gemini" and fake_voice.calls[0]["language"] == "ta"


def test_tamil_provider_is_configurable(client, app, customer_headers, fake_voice):
    app.config["AI_TRANSCRIBE_TAMIL_PROVIDER"] = "transcribe"
    try:
        joe_ready(client, customer_headers)
        fake_voice.replies["transcribe"] = "வணக்கம்"
        body = _send(client, customer_headers, language="ta").get_json()
        assert body["provider"] == "transcribe" and body["language"] == "ta"
    finally:
        app.config.pop("AI_TRANSCRIBE_TAMIL_PROVIDER")


def test_safari_mp4_is_accepted(client, customer_headers, fake_voice):
    joe_ready(client, customer_headers)
    fake_voice.replies["transcribe"] = "Track my order"
    res = _send(client, customer_headers, audio=MP4, mime="audio/mp4")
    assert res.status_code == 200 and fake_voice.calls[0]["mime"] == "audio/m4a"


def test_first_provider_failure_falls_back_once(client, customer_headers, fake_voice):
    from assistant.gemini_client import GeminiError
    joe_ready(client, customer_headers)
    fake_voice.replies["transcribe"] = GeminiError("server", 500)
    fake_voice.replies["gemini"] = "Track my latest order."
    body = _send(client, customer_headers).get_json()
    assert body["text"] == "Track my latest order." and body["provider"] == "gemini"
    assert [c["provider"] for c in fake_voice.calls] == ["transcribe", "gemini"]


def test_silence_is_no_speech_not_an_empty_message(client, customer_headers, fake_voice):
    joe_ready(client, customer_headers)
    fake_voice.replies.update(transcribe="", gemini="[[NO_SPEECH]]")
    res = _send(client, customer_headers)
    assert res.status_code == 422 and res.get_json()["code"] == "no_speech"


def test_gemini_quota_and_timeout_are_reported_clearly(client, app, customer_headers, fake_voice):
    from assistant.gemini_client import GeminiError
    joe_ready(client, customer_headers)
    fake_voice.replies.update(transcribe=GeminiError("rate_limited", 429), gemini="never reached")
    res = _send(client, customer_headers)
    assert res.status_code == 429 and res.get_json()["code"] == "voice_quota" and res.headers.get("Retry-After")
    assert [c["provider"] for c in fake_voice.calls] == ["transcribe"]  # same key and quota: no second try

    from assistant import quota
    with app.app_context():
        quota.clear_cooldown()
    fake_voice.calls.clear()
    fake_voice.replies.update(transcribe=GeminiError("timeout"), gemini=GeminiError("timeout"))
    res = _send(client, customer_headers)
    assert res.status_code == 503 and res.get_json()["code"] == "voice_timeout"


@pytest.mark.parametrize("audio, mime, duration, status, code", [
    (WEBM, "video/mp4", "3000", 415, "unsupported_audio"),
    (b"%PDF-1.7" + b"\x00" * 4000, "audio/webm", "3000", 415, "unsupported_audio"),
    (b"", "audio/webm", "3000", 400, "empty_audio"),
    (WEBM, "audio/webm", "200", 400, "audio_too_short"),
    (WEBM, "audio/webm", "95000", 413, "audio_too_long"),
])
def test_bad_recordings_are_refused_before_google(client, customer_headers, fake_voice, audio, mime, duration,
                                                  status, code):
    joe_ready(client, customer_headers)
    res = _send(client, customer_headers, audio=audio, mime=mime, duration=duration)
    assert res.status_code == status and res.get_json()["code"] == code, res.get_json()
    assert fake_voice.calls == []


def test_upload_size_limit(client, app, customer_headers, fake_voice):
    joe_ready(client, customer_headers)
    app.config["AI_VOICE_MAX_BYTES"] = 5000
    try:
        res = _send(client, customer_headers, audio=WEBM + b"\x00" * 10_000)
        assert res.status_code == 413 and fake_voice.calls == []
    finally:
        app.config.pop("AI_VOICE_MAX_BYTES")


def test_bad_language_is_refused(client, customer_headers, fake_voice):
    joe_ready(client, customer_headers)
    res = _send(client, customer_headers, language="fr")
    assert res.status_code == 400 and res.get_json()["code"] == "bad_language"


def test_needs_sign_in_privacy_notice_and_joe_on(client, customer_headers, admin_headers, fake_voice):
    assert _send(client, {}).status_code == 401
    res = _send(client, customer_headers)  # notice not accepted yet
    assert res.status_code == 428
    joe_ready(client, customer_headers)
    client.patch("/api/admin/ai/settings", json={"enabled": False}, headers=admin_headers)
    try:
        assert _send(client, customer_headers).status_code == 503
    finally:
        client.patch("/api/admin/ai/settings", json={"enabled": True}, headers=admin_headers)


def test_voice_switch(client, app, customer_headers, fake_voice):
    joe_ready(client, customer_headers)
    app.config["AI_VOICE_ENABLED"] = False
    try:
        assert client.get("/api/ai/status").get_json()["voice"]["enabled"] is False
        res = _send(client, customer_headers)
        assert res.status_code == 503 and res.get_json()["code"] == "voice_off"
    finally:
        app.config.pop("AI_VOICE_ENABLED")
    assert client.get("/api/ai/status").get_json()["voice"] == {"enabled": True, "maxSeconds": 60,
                                                                "languages": ["auto", "en", "ta"]}


def test_per_user_rate_limit(client, app, customer_headers, fake_voice):
    joe_ready(client, customer_headers)
    fake_voice.replies["transcribe"] = "hello"
    app.config.update(RATE_LIMITS_ENABLED=True, AI_VOICE_PER_10MIN=2)
    try:
        assert _send(client, customer_headers).status_code == 200
        assert _send(client, customer_headers).status_code == 200
        res = _send(client, customer_headers)
        assert res.status_code == 429 and res.get_json()["code"] == "voice_limit"
    finally:
        app.config.pop("AI_VOICE_PER_10MIN")


def test_no_temporary_files_and_upload_closed(client, customer_headers, fake_voice, monkeypatch, tmp_path):
    """The audio is only ever in memory: nothing is written to disk, and Werkzeug's spooled upload is closed."""
    import tempfile
    joe_ready(client, customer_headers)
    fake_voice.replies["transcribe"] = "hello"
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    big = WEBM + b"\x00" * 900_000  # large enough for Werkzeug to spool to a temporary file
    assert _send(client, customer_headers, audio=big, duration="50000").status_code == 200
    assert list(tmp_path.iterdir()) == []


def test_voice_text_then_send_is_a_normal_joe_message(client, customer_headers, fake_voice, fake_gemini):
    """Voice -> text -> the user edits and sends it through the normal chat endpoint."""
    from conftest import answer, ask
    conv = joe_ready(client, customer_headers)
    fake_voice.replies["gemini"] = "எனக்கு 100 ரூபாய்க்குள் ஒரு நல்ல lunch recommend பண்ணுங்க."
    text = _send(client, customer_headers, language="ta").get_json()["text"]
    edited = text.replace("100", "300")
    fake_gemini.script(answer("இதோ சில பரிந்துரைகள்.", language="ta"))
    res = ask(client, customer_headers, conv, edited)
    assert res.status_code == 200, res.get_json()
    msgs = client.get(f"/api/ai/conversations/{conv}", headers=customer_headers).get_json()["messages"]
    assert msgs[-2]["role"] == "user" and msgs[-2]["text"] == edited  # the original Tamil, as edited
