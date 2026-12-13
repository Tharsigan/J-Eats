"use client";

import { Button } from "@/components/ui/Button";
import {
  checkEventImageFile,
  cropRect,
  EVENT_IMAGE_ACCEPT,
  IMAGE_MIN,
  IMAGE_SIZE,
} from "@/lib/events/rules";
import { cn } from "@/lib/utils";
import { ImagePlus, Move, Trash2, ZoomIn } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

export type CroppedImage = { blob: Blob; previewUrl: string };

/** The frame a crop is made for. Without one the field keeps the event 3:4 frame. */
export type CropSpec = {
  ratio: number;
  label: string;
  width: number;
  height: number;
  minWidth: number;
  minHeight: number;
};

const EVENT_SPEC: CropSpec = {
  ratio: IMAGE_SIZE.width / IMAGE_SIZE.height,
  label: "3:4",
  width: IMAGE_SIZE.width,
  height: IMAGE_SIZE.height,
  minWidth: IMAGE_MIN.width,
  minHeight: IMAGE_MIN.height,
};

/**
 * Choose a stall image or movie poster and crop it to 3:4.
 * Drag the picture to move it inside the frame and use the slider to zoom. The crop is drawn at
 * 1080 x 1440 as a JPEG: always exactly 3:4, so nothing is ever stretched.
 */
export function ImageCropField({
  label,
  value,
  onChange,
  error,
  id = "event-image",
  spec = EVENT_SPEC,
  hint,
}: {
  label: string;
  value: CroppedImage | null;
  onChange: (img: CroppedImage | null) => void;
  error?: string;
  id?: string;
  /** Another frame, e.g. 16:9 for Explore ads or 4:3 for featured foods. */
  spec?: CropSpec;
  /** Replaces the line under the label. */
  hint?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const preview = useRef<HTMLCanvasElement>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [zoom, setZoom] = useState(1);
  const [focus, setFocus] = useState({ x: 0.5, y: 0.5 });
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const drag = useRef<{ x: number; y: number; fx: number; fy: number } | null>(null);

  const draw = useCallback(
    (canvas: HTMLCanvasElement, w: number, h: number) => {
      if (!img) return;
      const r = cropRect(img.naturalWidth, img.naturalHeight, zoom, focus.x, focus.y, spec.ratio);
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, w, h);
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(img, r.x, r.y, r.w, r.h, 0, 0, w, h);
    },
    [img, zoom, focus, spec.ratio],
  );

  // Live preview while editing.
  useEffect(() => {
    if (img && preview.current) draw(preview.current, 400, Math.round(400 / spec.ratio));
  }, [img, draw, spec.ratio]);

  const crop = img ? cropRect(img.naturalWidth, img.naturalHeight, zoom, focus.x, focus.y, spec.ratio) : null;
  const tooSmall = !!crop && (crop.w < spec.minWidth - 1 || crop.h < spec.minHeight - 1);

  // Export the 1080 x 1440 crop shortly after the last change.
  useEffect(() => {
    if (!img) return;
    if (tooSmall) {
      if (value) onChange(null);
      return;
    }
    const t = window.setTimeout(() => {
      const canvas = document.createElement("canvas");
      draw(canvas, spec.width, spec.height);
      canvas.toBlob(
        (blob) => {
          if (!blob) return setProblem("Your browser could not prepare this image.");
          if (value?.previewUrl) URL.revokeObjectURL(value.previewUrl);
          onChange({ blob, previewUrl: URL.createObjectURL(blob) });
        },
        "image/jpeg",
        0.88,
      );
    }, 250);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [img, zoom, focus, tooSmall]);

  function pick(file: File | undefined) {
    setProblem("");
    if (!file) return;
    const bad = checkEventImageFile(file);
    if (bad) {
      setProblem(bad);
      if (input.current) input.current.value = "";
      return;
    }
    setBusy(true);
    const url = URL.createObjectURL(file);
    const el = new Image();
    el.onload = () => {
      setBusy(false);
      if (el.naturalWidth < spec.minWidth || el.naturalHeight < spec.minHeight) {
        URL.revokeObjectURL(url);
        setProblem(`The image is too small. Use at least ${spec.minWidth} × ${spec.minHeight} pixels (${spec.width} × ${spec.height} recommended).`);
        return;
      }
      setZoom(1);
      setFocus({ x: 0.5, y: 0.5 });
      setImg(el);
    };
    el.onerror = () => {
      setBusy(false);
      URL.revokeObjectURL(url);
      setProblem("This file could not be read as an image.");
    };
    el.src = url;
    if (input.current) input.current.value = "";
  }

  function remove() {
    if (value?.previewUrl) URL.revokeObjectURL(value.previewUrl);
    setImg(null);
    setProblem("");
    onChange(null);
  }

  function onPointerDown(e: React.PointerEvent) {
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY, fx: focus.x, fy: focus.y };
  }

  function onPointerMove(e: React.PointerEvent) {
    if (!drag.current || !img) return;
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const r = cropRect(img.naturalWidth, img.naturalHeight, zoom, focus.x, focus.y, spec.ratio);
    // One frame width dragged = one crop width moved, in the opposite direction (like moving the photo).
    const dx = ((e.clientX - drag.current.x) / box.width) * (r.w / img.naturalWidth);
    const dy = ((e.clientY - drag.current.y) / box.height) * (r.h / img.naturalHeight);
    const half = { x: r.w / img.naturalWidth / 2, y: r.h / img.naturalHeight / 2 };
    const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
    setFocus({
      x: clamp(drag.current.fx - dx, half.x, 1 - half.x),
      y: clamp(drag.current.fy - dy, half.y, 1 - half.y),
    });
  }

  const shown =
    problem ||
    (tooSmall ? `This crop is too small (under ${spec.minWidth} × ${spec.minHeight} pixels). Zoom out or use a larger image.` : "") ||
    error;

  return (
    <div className="text-sm font-semibold">
      <span id={`${id}-label`}>{label}</span>
      <p className="mt-1 text-xs font-normal text-muted">
        {hint ?? `Optional · ${spec.label}, ${spec.width} × ${spec.height} recommended · JPG, JPEG, PNG or WebP · max 5 MB`}
      </p>
      <div className="mt-3 flex flex-col gap-4 sm:flex-row sm:items-start">
        <div
          className={cn(
            "relative shrink-0 overflow-hidden rounded-2xl border border-border bg-surface-2 shadow-[0_12px_26px_rgba(11,27,58,0.18)]",
            img && "cursor-grab touch-none active:cursor-grabbing",
          )}
          style={{ aspectRatio: String(spec.ratio), width: spec.ratio > 1 ? "min(100%, 18rem)" : "11rem" }}
          onPointerDown={img ? onPointerDown : undefined}
          onPointerMove={img ? onPointerMove : undefined}
          onPointerUp={() => (drag.current = null)}
          onPointerCancel={() => (drag.current = null)}
          aria-labelledby={`${id}-label`}
          role={img ? "img" : undefined}
        >
          {img ? (
            <canvas ref={preview} className="h-full w-full" />
          ) : (
            <button
              type="button"
              onClick={() => input.current?.click()}
              className="flex h-full w-full flex-col items-center justify-center gap-2 p-3 text-center text-xs font-normal text-muted hover:text-text"
            >
              <ImagePlus className="h-7 w-7" />
              {busy ? "Opening image…" : "Choose an image"}
              <span className="text-[11px]">{spec.label} frame</span>
            </button>
          )}
        </div>
        <div className="min-w-0 flex-1 space-y-3 font-normal">
          <input
            ref={input}
            id={id}
            type="file"
            accept={EVENT_IMAGE_ACCEPT}
            className="sr-only"
            aria-invalid={shown ? true : undefined}
            aria-describedby={shown ? `${id}-error` : undefined}
            onChange={(e) => pick(e.target.files?.[0])}
          />
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" variant="outline" onClick={() => input.current?.click()}>
              <ImagePlus className="h-4 w-4" /> {img ? "Choose another" : "Upload image"}
            </Button>
            {img && (
              <Button type="button" size="sm" variant="ghost" onClick={remove}>
                <Trash2 className="h-4 w-4" /> Remove
              </Button>
            )}
          </div>
          {img && (
            <>
              <label className="block text-xs text-muted">
                <span className="mb-1 flex items-center gap-1.5">
                  <ZoomIn className="h-3.5 w-3.5" /> Zoom
                </span>
                <input
                  type="range"
                  min={1}
                  max={3}
                  step={0.01}
                  value={zoom}
                  onChange={(e) => setZoom(Number(e.target.value))}
                  className="w-full accent-[var(--blue)]"
                  aria-label="Zoom the image"
                />
              </label>
              <p className="flex items-center gap-1.5 text-xs text-muted">
                <Move className="h-3.5 w-3.5" /> Drag the image to choose what shows inside the {spec.label} frame.
              </p>
              <p className="text-xs text-muted">
                Source {img.naturalWidth} × {img.naturalHeight} · saved as {spec.width} × {spec.height}
                {value ? " · ready" : " · preparing…"}
              </p>
            </>
          )}
          {shown && (
            <p id={`${id}-error`} role="alert" className="note-danger rounded-xl px-3 py-2 text-xs font-semibold">
              {shown}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
