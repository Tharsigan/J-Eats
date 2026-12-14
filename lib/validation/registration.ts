/**
 * Field-by-field checks for the registration forms. They mirror the rules the
 * Flask API enforces in POST /auth/register, so a form the browser accepts is
 * one the server will accept too, and each problem is shown beside its field.
 */

import { isFacultyCode } from "../faculties";

export const MIN_PASSWORD = 8; // backend/password_policy.py (Campus Shield C7)
export const MAX_PASSWORD = 128;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export type FieldErrors = Partial<Record<string, string>>;

export function checkName(value: string, label = "your full name"): string | undefined {
  const v = value.trim();
  if (!v) return `Enter ${label}.`;
  if (v.length > 120) return "Keep this to 120 characters or fewer.";
}

export function checkEmail(value: string): string | undefined {
  const v = value.trim();
  if (!v) return "Enter your email address.";
  if (!EMAIL_RE.test(v) || v.length > 160) return "Enter a valid email address, like name@example.com.";
}

export function checkPassword(value: string): string | undefined {
  if (!value) return "Choose a password.";
  if (value.length < MIN_PASSWORD) {
    return `Use at least ${MIN_PASSWORD} characters (you have ${value.length}).`;
  }
  if (value.length > MAX_PASSWORD) return `Use ${MAX_PASSWORD} characters or fewer.`;
}

export function checkIdNumber(value: string, label: string): string | undefined {
  const v = value.trim();
  if (!v) return `Enter your ${label}.`;
  if (v.length > 40) return "Keep this to 40 characters or fewer.";
}

/**
 * A Sri Lankan mobile number in E.164 (+94771234567), or null. Mirrors backend/phone.py:
 * accepts 0771234567, 771234567, 94771234567, +94 77 123 4567, (077) 123-4567.
 */
export function normalizeMobile(raw: string): string | null {
  let s = raw.trim().replace(/[\s\-().]/g, "");
  if (!s) return null;
  if (s.startsWith("00")) s = `+${s.slice(2)}`;
  let candidate: string;
  if (s.startsWith("+")) candidate = s;
  else if (s.startsWith("94") && s.length === 11) candidate = `+${s}`;
  else if (s.startsWith("0") && s.length === 10) candidate = `+94${s.slice(1)}`;
  else if (s.startsWith("7") && s.length === 9) candidate = `+94${s}`;
  else return null;
  return /^\+947[0-8]\d{7}$/.test(candidate) ? candidate : null;
}

export function checkMobile(value: string): string | undefined {
  if (!value.trim()) return "Enter your mobile number.";
  if (!normalizeMobile(value)) return "Enter a Sri Lankan mobile number, like 077 123 4567.";
}

export function checkRequired(value: string, label: string): string | undefined {
  const v = value.trim();
  if (!v) return `Enter your ${label}.`;
  if (v.length > 500) return "Keep this to 500 characters or fewer.";
}

/** Customer -> Student only: a faculty picked from the list. */
export function checkFaculty(value: string): string | undefined {
  if (!value) return "Choose your faculty.";
  if (!isFacultyCode(value)) return "Choose a faculty from the list.";
}

export function checkDocument(file: File | null, label: string): string | undefined {
  if (!file) return `Attach your ${label}.`;
}

/** Drops the fields that passed, so an empty object means the form is valid. */
export function collectErrors(errors: FieldErrors): FieldErrors {
  return Object.fromEntries(Object.entries(errors).filter(([, msg]) => Boolean(msg)));
}

export function summarize(errors: FieldErrors): string {
  const count = Object.keys(errors).length;
  return count === 1 ? "Fix the highlighted field below." : `Fix the ${count} highlighted fields below.`;
}
