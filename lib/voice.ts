/**
 * Joe's voice input, the parts that don't need a microphone: which recording format the browser
 * can make, how the words join what is already typed, the language choice, and what to say when
 * something goes wrong. The component (components/assistant/JoeVoiceInput) uses these; the tests
 * in tests/frontend/voice.test.ts check them without a browser.
 *
 * Voice never sends anything: the words land in the message box for the person to read, edit and send.
 */

export type VoiceLanguage = "auto" | "en" | "ta";

export const VOICE_LANGUAGES: { id: VoiceLanguage; label: string; hint: string }[] = [
  { id: "auto", label: "Auto", hint: "English, Tamil or a mix" },
  { id: "en", label: "English", hint: "English" },
  { id: "ta", label: "தமிழ்", hint: "Tamil" },
];

const LANGUAGE_KEY = "jeats.joe.voiceLanguage";

/** Formats in order of preference. Chrome, Edge and Firefox make WebM/Opus or Ogg; Safari makes MP4/AAC. */
export const RECORDING_TYPES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/ogg;codecs=opus",
  "audio/ogg",
  "audio/mp4;codecs=mp4a.40.2",
  "audio/mp4",
  "audio/aac",
];

/** The first format the browser can record, or "" to let it choose. */
export function pickRecordingType(isTypeSupported: ((type: string) => boolean) | undefined): string {
  if (!isTypeSupported) return "";
  for (const type of RECORDING_TYPES) {
    try {
      if (isTypeSupported(type)) return type;
    } catch {
      // some browsers throw for unknown strings: try the next
    }
  }
  return "";
}

/** The plain type the server checks ("audio/webm;codecs=opus" → "audio/webm"). */
export function baseType(type: string): string {
  return (type.split(";")[0] || "").trim().toLowerCase() || "audio/webm";
}

export function fileNameFor(type: string): string {
  const ext: Record<string, string> = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "aac",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
  };
  return `joe-voice.${ext[baseType(type)] ?? "webm"}`;
}

/**
 * Put the spoken words after what is already typed, never over it. Joined with one space (or kept
 * on a new line if the person ended with one), then cut to the message limit.
 */
export function mergeTranscript(existing: string, spoken: string, max: number): string {
  const words = spoken.replace(/\s+/g, " ").trim();
  if (!words) return existing;
  if (!existing.trim()) return words.slice(0, max);
  const sep = /\s$/.test(existing) ? "" : " ";
  return (existing + sep + words).slice(0, max);
}

/** "0:07", "1:00". */
export function formatDuration(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export function loadVoiceLanguage(storage: Pick<Storage, "getItem"> | undefined): VoiceLanguage {
  try {
    const saved = storage?.getItem(LANGUAGE_KEY);
    return saved === "en" || saved === "ta" || saved === "auto" ? saved : "auto";
  } catch {
    return "auto";
  }
}

export function saveVoiceLanguage(storage: Pick<Storage, "setItem"> | undefined, lang: VoiceLanguage) {
  try {
    storage?.setItem(LANGUAGE_KEY, lang);
  } catch {
    // private mode or full storage: the choice just won't be remembered
  }
}

export type VoiceProblem = {
  message: string;
  /** Retry sends the same recording again (no need to speak again). */
  retry: "upload" | "record" | "none";
};

/** What went wrong with the microphone, from getUserMedia's or MediaRecorder's error name. */
export function micProblem(name: string | undefined): VoiceProblem {
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return {
        message: "Joe can't use your microphone. Allow microphone access for this site in your browser, then try again.",
        retry: "record",
      };
    case "NotFoundError":
    case "OverconstrainedError":
      return { message: "No microphone was found. Plug one in or type your message instead.", retry: "record" };
    case "NotReadableError":
    case "AbortError":
      return {
        message: "Your microphone is busy in another app. Close it there and try again.",
        retry: "record",
      };
    default:
      return { message: "The recording didn't work. Please try again or type your message.", retry: "record" };
  }
}

/** What to tell the person when the server couldn't turn the recording into text. */
export function transcribeProblem(err: { status?: number; code?: string; retryAfter?: number; message?: string }): VoiceProblem {
  const wait = err.retryAfter ? ` Try again in ${err.retryAfter < 90 ? `${err.retryAfter} seconds` : `${Math.ceil(err.retryAfter / 60)} minutes`}.` : "";
  switch (err.code) {
    case "no_speech":
      return { message: "Joe didn't catch any words. Speak a little closer to the microphone and try again.", retry: "record" };
    case "audio_too_short":
    case "empty_audio":
      return { message: "That recording was too short. Hold on a moment longer and speak.", retry: "record" };
    case "audio_too_long":
    case "audio_too_large":
      return { message: err.message || "That recording is too long. Try a shorter message.", retry: "record" };
    case "unsupported_audio":
      return { message: "Your browser recorded in a format Joe can't read. Please type your message.", retry: "none" };
    case "bad_language":
      return { message: "Choose Auto, English or தமிழ் and try again.", retry: "upload" };
    case "voice_limit":
      return { message: `You've used voice a lot just now.${wait || " Try again in a few minutes."} You can still type.`, retry: "none" };
    case "voice_quota":
      return { message: `Joe's voice service is busy.${wait || " Try again in a minute."} You can still type.`, retry: "upload" };
    case "voice_timeout":
      return { message: "That took too long. Try again.", retry: "upload" };
    case "voice_off":
      return { message: "Voice input is turned off right now. Please type your message.", retry: "none" };
    case "privacy_notice_required":
      return { message: "Accept Joe's privacy notice first, then try again.", retry: "none" };
  }
  if (err.status === 0) return { message: "Can't reach J-Eats. Check your connection and try again.", retry: "upload" };
  if (err.status === 401) return { message: "Please sign in again to use voice.", retry: "none" };
  return { message: "Joe couldn't turn that into text. Try again or type your message.", retry: "upload" };
}

/** Bar heights (0..1) from one frame of time-domain samples (0..255, 128 = silence). */
export function levelsFrom(samples: ArrayLike<number>, bars: number): number[] {
  const out: number[] = [];
  const step = Math.max(1, Math.floor(samples.length / bars));
  for (let b = 0; b < bars; b++) {
    let peak = 0;
    for (let i = b * step; i < Math.min(samples.length, (b + 1) * step); i++) {
      peak = Math.max(peak, Math.abs((samples[i] ?? 128) - 128) / 128);
    }
    out.push(Math.min(1, 0.12 + peak * 1.8));
  }
  return out;
}
