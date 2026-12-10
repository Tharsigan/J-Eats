/**
 * Field-by-field checks for the registration forms. They mirror the rules the
 * Flask API enforces in POST /auth/register, so a form the browser accepts is
 * one the server will accept too, and each problem is shown beside its field.
 */

import { isFacultyCode } from "../faculties";

export const MIN_PASSWORD = 6;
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
