"use client";

import { cn } from "@/lib/utils";
import { CircleAlert, CloudUpload, FileText, RefreshCw, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

const ACCEPT = ".pdf,.jpg,.jpeg,.png";
const MAX_BYTES = 5 * 1024 * 1024;
const ALLOWED = ["application/pdf", "image/jpeg", "image/png", "image/jpg"];

function isAllowed(file: File) {
  const ext = file.name.toLowerCase().slice(file.name.lastIndexOf("."));
  return ALLOWED.includes(file.type) || [".pdf", ".jpg", ".jpeg", ".png"].includes(ext);
}

function formatSize(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Verification document picker: a click-or-drop zone that becomes a file card once chosen. */
export function DocumentUploadField({
  label,
  hint,
  file,
  onChange,
  error,
}: {
  label: string;
  hint: string;
  file: File | null;
  onChange: (file: File | null) => void;
  error?: string;
}) {
  const id = useId();
  const [preview, setPreview] = useState("");
  const [localError, setLocalError] = useState("");
  const [drag, setDrag] = useState(false);
  const previewRef = useRef("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    return () => {
      if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    };
  }, []);

  function assignFile(next: File | null) {
    if (previewRef.current) {
      URL.revokeObjectURL(previewRef.current);
      previewRef.current = "";
      setPreview("");
    }
    if (next && next.type.startsWith("image/")) {
      const url = URL.createObjectURL(next);
      previewRef.current = url;
      setPreview(url);
    }
    onChange(next);
  }

  /** Same checks for a picked file and a dropped one. Returns false when it was refused. */
  function accept(next: File | null) {
    if (!next) {
      setLocalError("");
      assignFile(null);
      return true;
    }
    if (!isAllowed(next) || next.size > MAX_BYTES) {
      setLocalError("Please upload a PDF or image under 5MB.");
      assignFile(null);
      return false;
    }
    setLocalError("");
    assignFile(next);
    return true;
  }

  function clear() {
    if (inputRef.current) inputRef.current.value = "";
    accept(null);
  }

  const message = localError || error;
  const isPdf = file && (file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf"));
  const errorId = `${id}-error`;

  return (
    <div>
      <p className="auth-label" id={`${id}-label`}>
        {label}
      </p>
      <p className="mt-0.5 text-xs text-[var(--auth-ink-faint)]">{hint}</p>

      <label
        htmlFor={id}
        data-drag={drag ? "true" : undefined}
        data-invalid={message ? "true" : undefined}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          const dropped = e.dataTransfer.files?.[0] ?? null;
          if (accept(dropped) && inputRef.current) inputRef.current.value = "";
        }}
        className={cn(
          "dropzone mt-2 flex cursor-pointer items-center gap-4 rounded-2xl p-4",
          file && "border-solid !border-[color-mix(in_srgb,var(--auth-green)_45%,transparent)]",
        )}
      >
        <input
          ref={inputRef}
          id={id}
          className="sr-only"
          type="file"
          aria-labelledby={`${id}-label`}
          aria-invalid={message ? true : undefined}
          aria-describedby={message ? errorId : undefined}
          accept={ACCEPT}
          onChange={(e) => {
            const next = e.target.files?.[0] ?? null;
            if (!accept(next)) e.target.value = "";
          }}
        />
        {file ? (
          <>
            {preview && !isPdf ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={preview} alt="" className="h-14 w-14 shrink-0 rounded-xl object-cover ring-1 ring-[var(--auth-line)]" />
            ) : (
              <span className="grid h-14 w-14 shrink-0 place-items-center rounded-xl bg-[var(--brand-soft)] text-[var(--auth-green)]">
                <FileText className="h-6 w-6" />
              </span>
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold text-[var(--auth-ink)]">{file.name}</span>
              <span className="mt-0.5 flex items-center gap-1.5 text-xs text-[var(--auth-ink-soft)]">
                <span className="h-1.5 w-1.5 rounded-full bg-[var(--auth-green)]" />
                Ready to submit · {formatSize(file.size)}
              </span>
            </span>
            <span className="hidden items-center gap-1 text-xs font-semibold text-[var(--auth-green)] sm:inline-flex">
              <RefreshCw className="h-3.5 w-3.5" /> Replace
            </span>
            <button
              type="button"
              onClick={(e) => {
                e.preventDefault();
                clear();
              }}
              aria-label={`Remove ${file.name}`}
              className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-[var(--auth-ink-faint)] hover:bg-[color-mix(in_srgb,var(--danger)_10%,transparent)] hover:text-[var(--danger)]"
            >
              <X className="h-4 w-4" />
            </button>
          </>
        ) : (
          <>
            <span className="grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-[var(--auth-card)] text-[var(--auth-green)] shadow-[var(--auth-shadow)] ring-1 ring-[var(--auth-line)]">
              <CloudUpload className="h-5 w-5" />
            </span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold text-[var(--auth-ink)]">
                <span className="text-[var(--auth-green)]">Click to upload</span> or drag and drop
              </span>
              <span className="mt-0.5 block text-xs text-[var(--auth-ink-faint)]">PDF, JPG, JPEG or PNG · max 5MB</span>
            </span>
          </>
        )}
      </label>
      {message && (
        <p id={errorId} role="alert" className="field-error auth-enter mt-1.5 flex items-start gap-1.5 text-xs font-medium">
          <CircleAlert aria-hidden className="mt-px h-3.5 w-3.5 shrink-0" />
          {message}
        </p>
      )}
    </div>
  );
}
