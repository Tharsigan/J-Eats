/**
 * Joe's voice input helpers (lib/voice): the recording format each browser can make, spoken words
 * joining (never replacing) typed text, the remembered language, and the message for each problem.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  baseType,
  fileNameFor,
  formatDuration,
  levelsFrom,
  loadVoiceLanguage,
  mergeTranscript,
  micProblem,
  pickRecordingType,
  saveVoiceLanguage,
  transcribeProblem,
} from "../../lib/voice";

test("Chrome and Firefox record WebM/Opus, Safari records MP4", () => {
  assert.equal(pickRecordingType((t) => t.startsWith("audio/webm")), "audio/webm;codecs=opus");
  assert.equal(pickRecordingType((t) => t === "audio/ogg;codecs=opus"), "audio/ogg;codecs=opus");
  assert.equal(pickRecordingType((t) => t === "audio/mp4"), "audio/mp4");
  assert.equal(pickRecordingType(() => false), "");
  assert.equal(pickRecordingType(undefined), "");
  assert.equal(pickRecordingType(() => { throw new Error("odd browser"); }), "");
});

test("the upload names the plain type and a matching file name", () => {
  assert.equal(baseType("audio/webm;codecs=opus"), "audio/webm");
  assert.equal(baseType(""), "audio/webm");
  assert.equal(fileNameFor("audio/mp4;codecs=mp4a.40.2"), "joe-voice.m4a");
  assert.equal(fileNameFor("audio/ogg"), "joe-voice.ogg");
  assert.equal(fileNameFor("something/else"), "joe-voice.webm");
});

test("spoken words go after typed text and never replace it", () => {
  assert.equal(mergeTranscript("", "  two chicken kottu  ", 100), "two chicken kottu");
  assert.equal(mergeTranscript("Order", "two chicken kottu", 100), "Order two chicken kottu");
  assert.equal(mergeTranscript("Order\n", "two kottu", 100), "Order\ntwo kottu");
  assert.equal(mergeTranscript("keep me", "   ", 100), "keep me");
  assert.equal(mergeTranscript("abc", "defghij", 6), "abc de");
});

test("Tamil and mixed speech is inserted exactly as written, not translated", () => {
  assert.equal(mergeTranscript("", "எனக்கு ஒரு chicken kottu வேணும்", 100), "எனக்கு ஒரு chicken kottu வேணும்");
  assert.equal(mergeTranscript("Hi", "வணக்கம்", 100), "Hi வணக்கம்");
});

test("the timer reads minutes and seconds", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(7_900), "0:07");
  assert.equal(formatDuration(60_000), "1:00");
  assert.equal(formatDuration(-5), "0:00");
});

test("the language choice is remembered and bad values fall back to Auto", () => {
  const store = new Map<string, string>();
  const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
  assert.equal(loadVoiceLanguage(storage), "auto");
  saveVoiceLanguage(storage, "ta");
  assert.equal(loadVoiceLanguage(storage), "ta");
  store.set("jeats.joe.voiceLanguage", "fr");
  assert.equal(loadVoiceLanguage(storage), "auto");
  assert.equal(loadVoiceLanguage({ getItem: () => { throw new Error("private mode"); } }), "auto");
  assert.doesNotThrow(() => saveVoiceLanguage({ setItem: () => { throw new Error("full"); } }, "en"));
  assert.equal(loadVoiceLanguage(undefined), "auto");
});

test("microphone problems explain what to do", () => {
  assert.match(micProblem("NotAllowedError").message, /Allow microphone access/);
  assert.match(micProblem("NotFoundError").message, /No microphone/);
  assert.match(micProblem("NotReadableError").message, /busy/);
  assert.equal(micProblem("NotAllowedError").retry, "record");
  assert.equal(micProblem(undefined).retry, "record");
});

test("server problems: retry the same audio only when that can help", () => {
  assert.equal(transcribeProblem({ code: "voice_timeout" }).retry, "upload");
  assert.equal(transcribeProblem({ status: 0 }).retry, "upload");
  assert.equal(transcribeProblem({ status: 500 }).retry, "upload");
  assert.equal(transcribeProblem({ code: "no_speech" }).retry, "record");
  assert.equal(transcribeProblem({ code: "audio_too_short" }).retry, "record");
  assert.equal(transcribeProblem({ code: "unsupported_audio" }).retry, "none");
  assert.equal(transcribeProblem({ code: "voice_off" }).retry, "none");
  assert.equal(transcribeProblem({ code: "voice_limit", retryAfter: 120 }).retry, "none");
  assert.match(transcribeProblem({ code: "voice_quota", retryAfter: 30 }).message, /30 seconds/);
  assert.match(transcribeProblem({ code: "voice_limit", retryAfter: 600 }).message, /10 minutes/);
  assert.match(transcribeProblem({ code: "voice_limit" }).message, /still type/);
});

test("the waveform is quiet in silence and taller when speaking", () => {
  const silence = levelsFrom(new Uint8Array(512).fill(128), 24);
  assert.equal(silence.length, 24);
  assert.ok(silence.every((h) => h > 0.1 && h < 0.15));
  const loud = levelsFrom(Uint8Array.from({ length: 512 }, (_, i) => (i % 2 ? 228 : 28)), 24);
  assert.ok(loud.every((h) => h === 1));
});
