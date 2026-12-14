"use client";

/**
 * The mic in Joe's message box. Press it, speak (English, Tamil or both), press Stop: the words are
 * written into the box after whatever is already typed, for the person to check, edit and send.
 * It never sends anything by itself.
 *
 * The recording stays in this tab until it is uploaded once to J-Eats (/api/ai/transcribe), which
 * turns it into text with Gemini on the server and keeps nothing. Cancel throws it away. A failed
 * upload keeps it in memory so Retry doesn't need you to speak again; it is dropped when you close
 * the error, record again or close Joe. The bar keeps right padding so the floating Joe button
 * (which can sit over the panel corner when a live-order bar is showing) never covers Stop or Retry.
 */
import { Loader2, Mic, RotateCcw, Square, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/lib/api/client";
import { transcribeAudio } from "@/lib/api/assistant";
import {
  baseType,
  fileNameFor,
  formatDuration,
  levelsFrom,
  loadVoiceLanguage,
  micProblem,
  pickRecordingType,
  saveVoiceLanguage,
  transcribeProblem,
  VOICE_LANGUAGES,
  type VoiceLanguage,
  type VoiceProblem,
} from "@/lib/voice";

import { JoeMascot } from "./JoeMascot";

type Phase = "idle" | "starting" | "recording" | "processing" | "error";
type Take = { blob: Blob; type: string; ms: number };

const BARS = 24;
const QUIET = Array.from({ length: BARS }, () => 0.12);

export function voiceSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    window.isSecureContext !== false &&
    typeof window.MediaRecorder !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia
  );
}

function reducedMotion() {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export function JoeVoiceInput({
  maxSeconds,
  disabled,
  onTranscript,
}: {
  maxSeconds: number;
  disabled?: boolean;
  /** The words heard. The panel adds them to the message box; it must not send them. */
  onTranscript: (text: string) => void;
}) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [levels, setLevels] = useState<number[]>(QUIET);
  const [problem, setProblem] = useState<VoiceProblem | null>(null);
  // Joe's panel only renders after a click, in the browser, so these read browser state directly.
  const [language, setLanguage] = useState<VoiceLanguage>(() =>
    loadVoiceLanguage(typeof window === "undefined" ? undefined : window.localStorage),
  );
  const [supported] = useState(voiceSupported);

  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const audioCtx = useRef<AudioContext | null>(null);
  const chunks = useRef<Blob[]>([]);
  const startedAt = useRef(0);
  const frame = useRef<number | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const cancelled = useRef(false);
  const upload = useRef<AbortController | null>(null);
  const take = useRef<Take | null>(null);
  const languageRef = useRef<VoiceLanguage>(language);
  const micButton = useRef<HTMLButtonElement>(null);

  /** Let go of the microphone, the meter and the timer. */
  const release = useCallback(() => {
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = null;
    if (timer.current) clearInterval(timer.current);
    timer.current = null;
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    void audioCtx.current?.close().catch(() => undefined);
    audioCtx.current = null;
    setLevels(QUIET);
  }, []);

  // Closing Joe mid-recording or mid-upload: stop everything and forget the audio.
  useEffect(
    () => () => {
      cancelled.current = true;
      upload.current?.abort();
      try {
        if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
      } catch {
        // already stopped
      }
      release();
      chunks.current = [];
      take.current = null;
    },
    [release],
  );

  const fail = useCallback((p: VoiceProblem) => {
    setProblem(p);
    setPhase("error");
  }, []);

  const send = useCallback(
    async (t: Take) => {
      setPhase("processing");
      setProblem(null);
      const ctrl = new AbortController();
      upload.current = ctrl;
      try {
        const res = await transcribeAudio(t.blob, {
          fileName: fileNameFor(t.type),
          language: languageRef.current,
          durationMs: t.ms,
          signal: ctrl.signal,
        });
        if (ctrl.signal.aborted) return;
        take.current = null; // done with the audio
        onTranscript(res.text);
        setPhase("idle");
      } catch (err) {
        if (ctrl.signal.aborted) return;
        const e = err instanceof ApiError ? err : { status: 0, message: String(err) };
        const p = transcribeProblem(e);
        if (p.retry !== "upload") take.current = null;
        fail(p);
      } finally {
        if (upload.current === ctrl) upload.current = null;
      }
    },
    [fail, onTranscript],
  );

  const stop = useCallback(() => {
    const r = recorder.current;
    if (r && r.state !== "inactive") r.stop();
  }, []);

  const start = useCallback(async () => {
    if (phase === "starting" || phase === "recording" || phase === "processing") return;
    take.current = null;
    setProblem(null);
    setElapsed(0);
    setPhase("starting");
    cancelled.current = false;
    let media: MediaStream;
    try {
      media = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
    } catch (err) {
      fail(micProblem((err as DOMException)?.name));
      return;
    }
    if (cancelled.current) {
      media.getTracks().forEach((t) => t.stop());
      return;
    }
    stream.current = media;

    const type = pickRecordingType(MediaRecorder.isTypeSupported?.bind(MediaRecorder));
    let rec: MediaRecorder;
    try {
      rec = new MediaRecorder(media, { ...(type ? { mimeType: type } : {}), audioBitsPerSecond: 32_000 });
    } catch (err) {
      release();
      fail(micProblem((err as DOMException)?.name));
      return;
    }
    recorder.current = rec;
    chunks.current = [];
    rec.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) chunks.current.push(e.data);
    };
    rec.onerror = () => {
      cancelled.current = true;
      release();
      chunks.current = [];
      fail(micProblem(undefined));
    };
    rec.onstop = () => {
      const ms = performance.now() - startedAt.current;
      release();
      const parts = chunks.current;
      chunks.current = [];
      recorder.current = null;
      if (cancelled.current) {
        setPhase("idle");
        return;
      }
      const recordedType = rec.mimeType || type || "audio/webm";
      const t: Take = { blob: new Blob(parts, { type: baseType(recordedType) }), type: recordedType, ms };
      take.current = t;
      void send(t);
    };

    // Level meter: one analyser on the same stream (nothing is recorded twice).
    if (!reducedMotion()) {
      try {
        const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (Ctx) {
          const ctx = new Ctx();
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 512;
          ctx.createMediaStreamSource(media).connect(analyser);
          audioCtx.current = ctx;
          const buf = new Uint8Array(analyser.fftSize);
          let last = 0;
          const tick = (now: number) => {
            if (now - last > 70) {
              analyser.getByteTimeDomainData(buf);
              setLevels(levelsFrom(buf, BARS));
              last = now;
            }
            frame.current = requestAnimationFrame(tick);
          };
          frame.current = requestAnimationFrame(tick);
        }
      } catch {
        // no meter: recording still works
      }
    }

    startedAt.current = performance.now();
    rec.start(250);
    setPhase("recording");
    timer.current = setInterval(() => {
      const ms = performance.now() - startedAt.current;
      setElapsed(ms);
      if (ms >= maxSeconds * 1000) stop(); // the limit: stop and use what was said
    }, 200);
  }, [phase, fail, release, send, stop, maxSeconds]);

  /** Throw the recording away. Typed text is untouched. */
  const cancel = useCallback(() => {
    cancelled.current = true;
    upload.current?.abort();
    upload.current = null;
    const r = recorder.current;
    if (r && r.state !== "inactive") r.stop();
    else release();
    chunks.current = [];
    take.current = null;
    setProblem(null);
    setPhase("idle");
    micButton.current?.focus();
  }, [release]);

  const retry = useCallback(() => {
    if (problem?.retry === "upload" && take.current) void send(take.current);
    else void start();
  }, [problem, send, start]);

  const choose = (lang: VoiceLanguage) => {
    setLanguage(lang);
    languageRef.current = lang;
    saveVoiceLanguage(window.localStorage, lang);
  };

  // Escape cancels while recording or processing.
  useEffect(() => {
    if (phase !== "recording" && phase !== "processing" && phase !== "starting") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        cancel();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [phase, cancel]);

  if (!supported) return null;

  const left = Math.max(0, maxSeconds * 1000 - elapsed);
  const nearEnd = phase === "recording" && left < 10_000;

  return (
    <>
      {phase !== "idle" && (
        <div
          className="absolute inset-x-3 bottom-full mb-2 rounded-2xl border border-border bg-bg-elevated p-3 shadow-lg sm:pr-16"
          role="group"
          aria-label="Voice message"
        >
          {(phase === "recording" || phase === "starting") && (
            <div className="flex items-center gap-3">
              <span className="relative flex h-3 w-3 shrink-0" aria-hidden>
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-red-500 opacity-60 motion-reduce:hidden" />
                <span className="relative inline-flex h-3 w-3 rounded-full bg-red-500" />
              </span>
              <div className="flex h-8 flex-1 items-center gap-[3px]" aria-hidden>
                {levels.map((h, i) => (
                  <span
                    key={i}
                    className="w-[3px] flex-1 rounded-full bg-brand transition-[height] duration-75"
                    style={{ height: `${Math.round(h * 100)}%` }}
                  />
                ))}
              </div>
              <span
                className={`shrink-0 font-mono text-xs tabular-nums ${nearEnd ? "font-semibold text-red-600" : "text-muted"}`}
                aria-live="off"
              >
                {formatDuration(elapsed)} / {formatDuration(maxSeconds * 1000)}
              </span>
              <span className="sr-only" role="status">
                {phase === "starting" ? "Starting the microphone" : "Recording. Press Stop when you're done."}
              </span>
            </div>
          )}

          {(phase === "recording" || phase === "starting") && (
            <div className="mt-2 flex items-center justify-between gap-2">
              <label className="flex items-center gap-1.5 text-[11px] text-muted">
                Language
                <select
                  value={language}
                  onChange={(e) => choose(e.target.value as VoiceLanguage)}
                  className="rounded-lg border border-border bg-surface px-1.5 py-1 text-[12px] text-text"
                  aria-label="Spoken language"
                >
                  {VOICE_LANGUAGES.map((l) => (
                    <option key={l.id} value={l.id} title={l.hint}>
                      {l.label}
                    </option>
                  ))}
                </select>
              </label>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={cancel}
                  className="inline-flex h-8 items-center gap-1 rounded-full px-3 text-xs font-semibold text-muted hover:bg-surface-2"
                >
                  <X className="h-3.5 w-3.5" aria-hidden /> Cancel
                </button>
                <button
                  type="button"
                  onClick={stop}
                  disabled={phase !== "recording"}
                  autoFocus
                  className="inline-flex h-8 items-center gap-1.5 rounded-full bg-red-600 px-3 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-60"
                >
                  <Square className="h-3 w-3 fill-current" aria-hidden /> Stop
                </button>
              </div>
            </div>
          )}

          {phase === "processing" && (
            <div className="flex items-center gap-3" role="status" aria-live="polite">
              <JoeMascot state="thinking" size={36} decorative />
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold text-text">Joe is writing down what you said…</p>
                <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-surface-2" aria-hidden>
                  <div className="joe-voice-progress h-full w-1/3 rounded-full bg-brand" />
                </div>
              </div>
              <button
                type="button"
                onClick={cancel}
                className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full px-3 text-xs font-semibold text-muted hover:bg-surface-2"
              >
                <X className="h-3.5 w-3.5" aria-hidden /> Cancel
              </button>
              <style>{`
.joe-voice-progress{animation:joe-voice-progress 1.2s ease-in-out infinite}
@keyframes joe-voice-progress{0%{transform:translateX(-100%)}100%{transform:translateX(300%)}}
@media (prefers-reduced-motion:reduce){.joe-voice-progress{animation:none;width:100%;opacity:.5}}`}</style>
            </div>
          )}

          {phase === "error" && problem && (
            <div className="flex items-start gap-3" role="alert">
              <JoeMascot state="confused" size={36} decorative />
              <p className="min-w-0 flex-1 text-xs text-text">{problem.message}</p>
              <div className="flex shrink-0 items-center gap-1">
                {problem.retry !== "none" && (
                  <button
                    type="button"
                    onClick={retry}
                    className="inline-flex h-8 items-center gap-1 rounded-full bg-brand px-3 text-xs font-semibold text-on-brand hover:bg-brand-hover"
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden /> {problem.retry === "upload" ? "Retry" : "Try again"}
                  </button>
                )}
                <button
                  type="button"
                  onClick={cancel}
                  aria-label="Close"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-full text-muted hover:bg-surface-2"
                >
                  <X className="h-4 w-4" aria-hidden />
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      <button
        ref={micButton}
        type="button"
        onClick={() => (phase === "recording" ? stop() : void start())}
        disabled={disabled || phase === "processing" || phase === "starting"}
        aria-label={phase === "recording" ? "Stop recording" : "Speak to Joe"}
        aria-pressed={phase === "recording"}
        title={phase === "recording" ? "Stop recording" : "Speak (English or தமிழ்)"}
        className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition-colors disabled:opacity-50 ${
          phase === "recording"
            ? "border-red-500 bg-red-500 text-white"
            : "border-border-strong bg-bg-elevated text-muted hover:border-brand hover:text-brand"
        }`}
      >
        {phase === "processing" || phase === "starting" ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        ) : phase === "recording" ? (
          <Square className="h-3.5 w-3.5 fill-current" aria-hidden />
        ) : (
          <Mic className="h-4 w-4" aria-hidden />
        )}
      </button>
    </>
  );
}
