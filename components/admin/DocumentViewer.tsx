"use client";

import { fetchVerificationDocument, isProtectedDocument } from "@/lib/api/admin";
import type { VerificationDocument } from "@/lib/types";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

type Loaded = { src: string; kind: "image" | "pdf" | "other" };

function kindOf(type: string, name: string): Loaded["kind"] {
  const t = type.toLowerCase();
  if (t.startsWith("image/")) return "image";
  if (t === "application/pdf") return "pdf";
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (["jpg", "jpeg", "png", "webp", "gif"].includes(ext)) return "image";
  if (ext === "pdf") return "pdf";
  return "other";
}

/**
 * Shows one verification document in a centred panel over the page, with the rest of the
 * page dimmed and blurred behind it. Closes with the X button, the Escape key or a click
 * on the backdrop. Images are shown whole; PDFs use the browser's own PDF viewer.
 */
export function DocumentViewer({ doc, onClose }: { doc: VerificationDocument; onClose: () => void }) {
  const isProtected = isProtectedDocument(doc.url);
  const [fetched, setFetched] = useState<Loaded | null>(null);
  const [error, setError] = useState("");
  const closeRef = useRef<HTMLButtonElement | null>(null);
  // Public URLs (demo data) are shown as they are; protected files are fetched below.
  const loaded: Loaded | null = isProtected
    ? fetched
    : { src: doc.url, kind: kindOf(doc.contentType || "", doc.name || doc.url) };

  // Protected files are fetched with the admin's token and shown from a blob URL.
  useEffect(() => {
    if (!isProtected) return;
    let objectUrl = "";
    let cancelled = false;
    fetchVerificationDocument(doc.url)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setFetched({ src: objectUrl, kind: kindOf(blob.type || doc.contentType || "", doc.name) });
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error && err.message ? err.message : "Could not load the document.");
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [isProtected, doc.url, doc.contentType, doc.name]);

  // The page behind does not scroll while the viewer is open, and focus returns afterwards.
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();
    return () => {
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return createPortal(
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/45 p-4 backdrop-blur-md sm:p-8"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`${doc.kind}: ${doc.name}`}
        className="flex h-[min(85vh,900px)] w-full max-w-4xl flex-col overflow-hidden rounded-[1.4rem] border border-border bg-surface shadow-2xl"
      >
        <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-3">
          <div className="min-w-0">
            <p className="truncate font-semibold">{doc.kind}</p>
            <p className="truncate text-xs text-muted">{doc.name}</p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {loaded && (
              <a href={loaded.src} target="_blank" rel="noreferrer" className="text-xs text-brand">
                Open in new tab ↗
              </a>
            )}
            <button
              ref={closeRef}
              type="button"
              onClick={onClose}
              aria-label="Close document"
              className="grid h-9 w-9 place-items-center rounded-full text-xl leading-none hover:bg-surface-2"
            >
              ×
            </button>
          </div>
        </div>
        <div className="flex min-h-0 flex-1 items-center justify-center bg-surface-2/40">
          {error ? (
            <p role="alert" className="note-danger m-6 rounded-xl px-3 py-2 text-sm">{error}</p>
          ) : !loaded ? (
            <p className="text-sm text-muted">Loading document…</p>
          ) : loaded.kind === "image" ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={loaded.src} alt={`${doc.kind} uploaded by the applicant`} className="max-h-full max-w-full object-contain p-4" />
          ) : loaded.kind === "pdf" ? (
            <iframe src={loaded.src} title={doc.name} className="h-full w-full border-0 bg-white" />
          ) : (
            <p className="m-6 text-sm text-muted">This file type can&apos;t be previewed here. Use “Open in new tab”.</p>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
