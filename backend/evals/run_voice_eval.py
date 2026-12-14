"""Joe's voice input against the REAL Gemini API: English, Tamil and mixed speech. Run by hand.

    cd backend
    python evals/run_voice_eval.py                         # speech made with Gemini TTS
    python evals/run_voice_eval.py --samples ~/joe-voice   # plus your own recordings
    python evals/run_voice_eval.py --only ta --delay 6

It needs GEMINI_API_KEY in backend/.env (the key never leaves this computer except to
Google) and no database. It calls the same two providers the app uses
(assistant/transcribe.py):

  transcribe  gemini-transcribe-1 through the Interactions API (AI_TRANSCRIBE_MODEL)
  gemini      the chat model (GEMINI_MODEL) with a "write exactly what is said" prompt

for every sample, once with the language the speaker chose (English or Tamil) and once on
Auto, and scores each answer with plain code:

  CER       character error rate against the reference text (lower is better)
  script    Tamil speech came back in Tamil script (not translated to English)
  errors    calls that failed, with Google's error

Samples
  * Synthetic: phrases below are spoken by a Gemini TTS voice (--tts-model) and saved as
    WAV; if ffmpeg is installed they are also re-encoded to WebM/Opus at 32 kbps, which is
    what Chrome records. Synthetic Tamil is cleaner than a real person, so also try:
  * Your own recordings (--samples DIR): any NAME.webm / .ogg / .m4a / .mp3 / .wav with a
    NAME.txt next to it holding exactly what was said. A file is read, sent, and not copied.

The report goes to evals/reports/<date>-voice.md (gitignored) and ends with the setting to
use: AI_TRANSCRIBE_TAMIL_PROVIDER=<the provider that kept Tamil best>.
This file lives outside tests/ so CI never calls Google.
"""
from __future__ import annotations

import argparse
import io
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))

TAMIL = re.compile(r"[஀-௿]")

# (id, language the speaker would choose, reference text). Numbers are written in digits, as Joe asks
# the models to write them; TTS and `say` read the digits aloud.
PHRASES = [
    ("en-1", "en", "I want two chicken kottu from the Central Canteen."),
    ("en-2", "en", "Where is my order? It has been 20 minutes."),
    ("en-3", "en", "Show me vegetarian food under 500 rupees."),
    ("ta-1", "ta", "எனக்கு இரண்டு கோழி கொத்து வேண்டும்."),
    ("ta-2", "ta", "என்னுடைய ஆர்டர் எங்கே இருக்கிறது?"),
    ("ta-3", "ta", "500 ரூபாய்க்குள் சைவ உணவு காட்டுங்கள்."),
    ("mix-1", "ta", "எனக்கு ஒரு chicken kottu வேணும், Central Canteen-ல இருந்து."),
    ("mix-2", "ta", "என்னோட order எப்போ வரும்?"),
    ("mix-3", "ta", "Wallet-ல எவ்வளவு balance இருக்கு?"),
]
VOCAB = ["J-Eats", "Joe", "Central Canteen", "kottu", "wallet", "rider", "order"]
AUDIO_TYPES = {".webm": "audio/webm", ".ogg": "audio/ogg", ".m4a": "audio/m4a", ".mp4": "audio/m4a",
               ".mp3": "audio/mp3", ".wav": "audio/wav", ".aac": "audio/aac", ".flac": "audio/flac"}


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    text = re.sub(r"[^\w\s஀-௿]", " ", text)  # punctuation does not count
    return " ".join(text.split())


def cer(ref: str, hyp: str) -> float:
    a, b = normalise(ref), normalise(hyp)
    if not a:
        return 0.0 if not b else 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return min(1.0, prev[-1] / len(a))


def pcm_to_wav(pcm: bytes, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def to_webm(wav: bytes) -> bytes | None:
    if not shutil.which("ffmpeg"):
        return None
    with tempfile.TemporaryDirectory() as tmp:  # deleted at once
        src, dst = Path(tmp, "in.wav"), Path(tmp, "out.webm")
        src.write_bytes(wav)
        run = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-ac", "1", "-c:a", "libopus",
                              "-b:a", "32k", str(dst)], capture_output=True)
        return dst.read_bytes() if run.returncode == 0 and dst.exists() else None


def speak(client, types, model: str, voice: str, text: str) -> bytes:
    res = client.models.generate_content(
        model=model,
        contents=text,  # only the words: an instruction here gets read aloud into the clip
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
        ),
    )
    part = res.candidates[0].content.parts[0]
    data = part.inline_data.data
    mime = part.inline_data.mime_type or ""
    rate = int(re.search(r"rate=(\d+)", mime).group(1)) if "rate=" in mime else 24000
    return pcm_to_wav(data, rate)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", type=Path, help="folder of your own recordings, each with a NAME.txt")
    ap.add_argument("--no-tts", action="store_true", help="only your own recordings")
    ap.add_argument("--only", default="", help="en, ta, mix (comma separated)")
    ap.add_argument("--providers", default="transcribe,gemini")
    ap.add_argument("--tts-model", default="gemini-3.8-flash-lite-tts")
    ap.add_argument("--voice", default="Kore")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between calls (free tier)")
    args = ap.parse_args()

    from flask import Flask

    from config import Config

    if not Config.GEMINI_API_KEY:
        sys.exit("GEMINI_API_KEY is not set in backend/.env")
    app = Flask("voice-eval")
    app.config.from_object(Config)
    from assistant import settings, transcribe

    samples: list[dict] = []
    with app.app_context():
        client, types = transcribe._client(beta=True)  # TTS speech_config is v1beta only
        if not args.no_tts:
            for sid, lang, ref in PHRASES:
                if args.only and not any(sid.startswith(o) for o in args.only.split(",")):
                    continue
                try:
                    wav = speak(client, types, args.tts_model, args.voice, ref)
                except Exception as exc:  # noqa: BLE001
                    print(f"TTS failed for {sid}: {type(exc).__name__}: {str(exc)[:200]}")
                    continue
                samples.append({"id": f"{sid} (wav)", "lang": lang, "ref": ref, "audio": wav, "mime": "audio/wav"})
                webm = to_webm(wav)
                if webm:
                    samples.append({"id": f"{sid} (webm)", "lang": lang, "ref": ref, "audio": webm,
                                    "mime": "audio/webm"})
                time.sleep(args.delay)
        if args.samples:
            for f in sorted(args.samples.expanduser().iterdir()):
                ref_file = f.with_suffix(".txt")
                if f.suffix.lower() not in AUDIO_TYPES or not ref_file.exists():
                    continue
                ref = ref_file.read_text(encoding="utf-8").strip()
                lang = "ta" if TAMIL.search(ref) else "en"
                samples.append({"id": f"yours: {f.name}", "lang": lang, "ref": ref, "audio": f.read_bytes(),
                                "mime": AUDIO_TYPES[f.suffix.lower()]})
        if not samples:
            sys.exit("No samples. Check --only, or give --samples with NAME.txt files.")

        calls = {"transcribe": transcribe._call_transcribe_model, "gemini": transcribe._call_gemini}
        providers = [p for p in args.providers.split(",") if p in calls]
        rows = []
        for s in samples:
            for provider in providers:
                for lang in (s["lang"], "auto"):
                    t0 = time.monotonic()
                    try:
                        text, err = transcribe._clean(calls[provider](s["audio"], s["mime"], lang, VOCAB)), ""
                    except Exception as exc:  # noqa: BLE001 - the report shows what Google said
                        text, err = "", f"{type(exc).__name__}: {str(exc)[:160]}"
                    ms = int((time.monotonic() - t0) * 1000)
                    row = {"sample": s["id"], "kind": "ta" if s["lang"] == "ta" else "en", "provider": provider,
                           "asked": lang, "ref": s["ref"], "text": text, "err": err, "ms": ms,
                           "cer": None if err else cer(s["ref"], text),
                           "script": None if s["lang"] != "ta" or err else bool(TAMIL.search(text))}
                    rows.append(row)
                    mark = "ERR" if err else f"CER {row['cer']:.2f}"
                    print(f"{s['id']:<22} {provider:<10} {lang:<4} {mark:<9} {err or text}")
                    time.sleep(args.delay)
        model = settings.get("AI_TRANSCRIBE_MODEL")
        chat_model = app.config["GEMINI_MODEL"]

    # ------------------------------------------------------------- summary
    def summary(provider: str, kind: str) -> dict:
        rs = [r for r in rows if r["provider"] == provider and r["kind"] == kind]
        ok = [r for r in rs if not r["err"]]
        scripts = [r["script"] for r in ok if r["script"] is not None]
        return {"n": len(rs), "errors": len(rs) - len(ok),
                "cer": statistics.mean(r["cer"] for r in ok) if ok else None,
                "script": (sum(scripts) / len(scripts)) if scripts else None,
                "ms": int(statistics.median(r["ms"] for r in ok)) if ok else None}

    lines = [f"# Joe voice eval, {date.today()}", "",
             f"transcribe = `{model}` (Interactions API), gemini = `{chat_model}`. "
             f"{len(samples)} samples, {len(rows)} calls.", "",
             "| Provider | Speech | Calls | Errors | Mean CER | Tamil kept in Tamil script | Median ms |",
             "|---|---|---|---|---|---|---|"]
    best: dict[str, tuple[float, str]] = {}
    for provider in providers:
        for kind in ("en", "ta"):
            s = summary(provider, kind)
            if not s["n"]:
                continue
            cer_s = "n/a" if s["cer"] is None else f"{s['cer']:.3f}"
            scr = "n/a" if s["script"] is None else f"{s['script']:.0%}"
            lines.append(f"| {provider} | {'Tamil / mixed' if kind == 'ta' else 'English'} | {s['n']} | "
                         f"{s['errors']} | {cer_s} | {scr} | {s['ms'] or 'n/a'} |")
            usable = s["cer"] is not None and s["errors"] <= s["n"] // 4 and (kind == "en" or (s["script"] or 0) >= 0.95)
            if usable and (kind not in best or s["cer"] < best[kind][0]):
                best[kind] = (s["cer"], provider)
    lines += ["", "## Every call", "", "| Sample | Provider | Asked | CER | Heard | Reference |", "|---|---|---|---|---|---|"]
    for r in rows:
        heard = (r["err"] or r["text"]).replace("|", "/")
        lines.append(f"| {r['sample']} | {r['provider']} | {r['asked']} | "
                     f"{'ERR' if r['err'] else format(r['cer'], '.2f')} | {heard} | {r['ref']} |")
    lines += ["", "## Settings to use", ""]
    lines.append(f"AI_TRANSCRIBE_PROVIDER={best['en'][1]}" if "en" in best else "English: no provider was good enough.")
    lines.append(f"AI_TRANSCRIBE_TAMIL_PROVIDER={best['ta'][1]}" if "ta" in best
                 else "Tamil: no provider kept Tamil well enough (95% Tamil script, at most 1 in 4 errors). "
                      "Leave Tamil voice to the fallback and say so to users.")
    report = "\n".join(lines) + "\n"
    out = HERE / "reports" / f"{date.today()}-voice.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print("\n" + "\n".join(lines[:4 + 2 * len(providers) + 2]) + "\n\n" + "\n".join(lines[-2:]))
    print(f"\nReport: {out}")
    return 0 if "ta" in best and "en" in best else 1


if __name__ == "__main__":
    sys.exit(main())
