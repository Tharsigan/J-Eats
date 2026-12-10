"use client";

import type { FieldErrors } from "@/lib/validation/registration";
import { useState } from "react";

/** Per-field error messages for a form, cleared field by field as the person edits. */
export function useFieldErrors() {
  const [errors, setErrors] = useState<FieldErrors>({});
  function clear(field: string) {
    setErrors((prev) => {
      if (!prev[field]) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
  }
  return { errors, setErrors, clear, hasErrors: Object.keys(errors).length > 0 };
}
