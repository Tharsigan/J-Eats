"use client";

import { CATEGORY_COLOR, MAP_HEIGHT, MAP_IMAGE, MAP_WIDTH, type CampusPlace } from "@/lib/campus-map/places";
import { cn } from "@/lib/utils";
import { Home, Maximize2, Minus, Plus, Utensils } from "lucide-react";
import Image from "next/image";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

/** Zoom is a multiple of the "whole map fits" scale. */
const MIN_ZOOM = 1;
const MAX_ZOOM = 4;
/** Pointer travel (px) before a press counts as a drag rather than a tap on a sticker. */
const DRAG_THRESHOLD = 5;

type View = { zoom: number; cx: number; cy: number };
const FIT: View = { zoom: 1, cx: 0.5, cy: 0.5 };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
/** The campus itself on the map image (px), without the title and the blank paper around it. */
const CAMPUS = { x0: 395, y0: 370, x1: 1795, y1: 1215 };

/** On portrait screens the campus is too wide to fit legibly: start on the canteen-dense east side. */
const PORTRAIT = { x0: 1000, y0: 480, x1: 1790, y1: 1150 };

/** Starting view: the whole campus fills the frame (zoom out further to see the full sheet). */
function homeView(w: number, h: number): View {
  const f = Math.min(w / MAP_WIDTH, h / MAP_HEIGHT) || 1;
  const box = w < h ? PORTRAIT : CAMPUS;
  const fitBox = Math.min(w / (box.x1 - box.x0), h / (box.y1 - box.y0)) * 0.96;
  return {
    zoom: clamp(fitBox / f, MIN_ZOOM, MAX_ZOOM),
    cx: (box.x0 + box.x1) / 2 / MAP_WIDTH,
    cy: (box.y0 + box.y1) / 2 / MAP_HEIGHT,
  };
}

/**
 * The illustrated campus map: the original campus map as a pannable, zoomable world with
 * illustrated stickers placed by normalised coordinates, so they stay on their buildings at
 * any zoom, size or orientation. The view is kept as zoom + map-centre, so resizing the window
 * keeps what the user was looking at.
 */
export function CampusWorldMap({
  places,
  selectedId,
  onSelect,
  children,
}: {
  places: CampusPlace[];
  selectedId?: string;
  onSelect: (place: CampusPlace) => void;
  /** Overlays inside the map frame (the info panel). */
  children?: React.ReactNode;
}) {
  const frameRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState<View>(FIT);
  const [animate, setAnimate] = useState(false);
  const [hoverId, setHoverId] = useState<string>();
  const started = useRef(false);
  const viewRef = useRef(view);
  const sizeRef = useRef(size);
  useLayoutEffect(() => {
    viewRef.current = view;
    sizeRef.current = size;
  });


  const fit = size.w && size.h ? Math.min(size.w / MAP_WIDTH, size.h / MAP_HEIGHT) : 0;

  /** Keep the map edge inside the frame: centre it when smaller than the frame, otherwise no gaps. */
  const clampView = useCallback((v: View): View => {
    const { w, h } = sizeRef.current;
    const f = Math.min(w / MAP_WIDTH, h / MAP_HEIGHT) || 1;
    const zoom = clamp(v.zoom, MIN_ZOOM, MAX_ZOOM);
    const s = f * zoom;
    const halfW = w / (2 * MAP_WIDTH * s);
    const halfH = h / (2 * MAP_HEIGHT * s);
    const cx = halfW >= 0.5 ? 0.5 : clamp(v.cx, halfW, 1 - halfW);
    const cy = halfH >= 0.5 ? 0.5 : clamp(v.cy, halfH, 1 - halfH);
    return { zoom, cx, cy };
  }, []);

  useLayoutEffect(() => {
    const el = frameRef.current;
    if (!el) return;
    // On resize or rotation keep the centre and zoom, and re-clamp to the new frame.
    const measure = () => {
      sizeRef.current = { w: el.clientWidth, h: el.clientHeight };
      setSize(sizeRef.current);
      if (!started.current && el.clientWidth && el.clientHeight) {
        started.current = true;
        setView(clampView(homeView(el.clientWidth, el.clientHeight)));
      } else {
        setView((v) => clampView(v));
      }
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [clampView]);

  /** Zoom by `factor` keeping the map point under (px, py) (frame coordinates) still. */
  const zoomAt = useCallback(
    (factor: number, px?: number, py?: number, smooth = true) => {
      const { w, h } = sizeRef.current;
      const f = Math.min(w / MAP_WIDTH, h / MAP_HEIGHT) || 1;
      const v = viewRef.current;
      const s = f * v.zoom;
      const zoom = clamp(v.zoom * factor, MIN_ZOOM, MAX_ZOOM);
      const s2 = f * zoom;
      const x = px ?? w / 2;
      const y = py ?? h / 2;
      // Map point (fraction) under the pointer now.
      const mx = v.cx + (x - w / 2) / (MAP_WIDTH * s);
      const my = v.cy + (y - h / 2) / (MAP_HEIGHT * s);
      const next = clampView({ zoom, cx: mx - (x - w / 2) / (MAP_WIDTH * s2), cy: my - (y - h / 2) / (MAP_HEIGHT * s2) });
      viewRef.current = next; // several wheel events can arrive before the next render
      setAnimate(smooth);
      setView(next);
    },
    [clampView],
  );

  // Mouse wheel / trackpad zoom. Needs a non-passive listener to stop the page scrolling.
  useEffect(() => {
    const el = frameRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0012)), e.clientX - r.left, e.clientY - r.top, false);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  // Drag to pan (mouse, pen, one finger) and pinch to zoom (two fingers).
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{ startX: number; startY: number; view: View; dragging: boolean; pinch?: { dist: number; zoom: number } }>(null);
  const suppressClick = useRef(false);

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    suppressClick.current = false;
    const pts = [...pointers.current.values()];
    gesture.current = {
      startX: e.clientX,
      startY: e.clientY,
      view: viewRef.current,
      dragging: pts.length > 1,
      pinch: pts.length === 2 ? { dist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y), zoom: viewRef.current.zoom } : undefined,
    };
    if (pts.length === 2) (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent) => {
    if (!pointers.current.has(e.pointerId) || !gesture.current) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const g = gesture.current;
    const pts = [...pointers.current.values()];
    const el = frameRef.current!;
    const r = el.getBoundingClientRect();
    if (g.pinch && pts.length >= 2) {
      const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
      const midX = (pts[0].x + pts[1].x) / 2 - r.left;
      const midY = (pts[0].y + pts[1].y) / 2 - r.top;
      const target = clamp((g.pinch.zoom * dist) / g.pinch.dist, MIN_ZOOM, MAX_ZOOM);
      zoomAt(target / viewRef.current.zoom, midX, midY, false);
      suppressClick.current = true;
      return;
    }
    const dx = e.clientX - g.startX;
    const dy = e.clientY - g.startY;
    if (!g.dragging && Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
    if (!g.dragging) {
      g.dragging = true;
      suppressClick.current = true;
      // Capture only once it is a drag, so a plain tap still reaches the sticker under it.
      el.setPointerCapture(e.pointerId);
    }
    const { w, h } = sizeRef.current;
    const s = (Math.min(w / MAP_WIDTH, h / MAP_HEIGHT) || 1) * g.view.zoom;
    setAnimate(false);
    setView(clampView({ zoom: g.view.zoom, cx: g.view.cx - dx / (MAP_WIDTH * s), cy: g.view.cy - dy / (MAP_HEIGHT * s) }));
  };

  const onPointerUp = (e: React.PointerEvent) => {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size === 1) {
      // One finger left after a pinch: carry on panning from here.
      const [p] = [...pointers.current.values()];
      gesture.current = { startX: p.x, startY: p.y, view: viewRef.current, dragging: true };
    } else if (pointers.current.size === 0) {
      gesture.current = null;
    }
  };

  const reset = () => {
    setAnimate(true);
    setView(clampView(homeView(size.w, size.h)));
  };

  const s = fit * view.zoom;
  const tx = size.w / 2 - view.cx * MAP_WIDTH * s;
  const ty = size.h / 2 - view.cy * MAP_HEIGHT * s;

  // Sticker size on screen: grows gently with zoom, so the map stays readable when zoomed out.
  const grow = Math.pow(view.zoom, 0.55);
  const small = size.w < 640;
  const canteenPx = clamp((small ? 34 : 44) * grow, 30, 120);
  const buildingPx = clamp((small ? 24 : 30) * grow, 22, 100);
  // Zoomed out, buildings are small blue dots so the canteens lead; their stickers appear as you zoom in.
  const buildingStickers = view.zoom >= (small ? 2.2 : 1.7);
  const showBuildingLabels = view.zoom >= 2.8;
  const showCanteenLabels = view.zoom >= (small ? 2 : 1.5);

  // Lower places draw on top (isometric stickers), canteens above buildings, the active one above all.
  const ordered = [...places].sort((a, b) => rank(a) - rank(b) || a.y - b.y);

  return (
    <div
      ref={frameRef}
      className="relative h-full w-full cursor-grab touch-none select-none overflow-hidden active:cursor-grabbing bg-[#f7f4e7] dark:bg-[#1b2232]"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onDoubleClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        zoomAt(1.8, e.clientX - r.left, e.clientY - r.top);
      }}
      role="application"
      aria-label="Illustrated campus map. Drag to move, scroll or pinch to zoom."
    >
      {fit > 0 && (
        <div
          className={cn("absolute left-0 top-0 origin-top-left", animate && "transition-transform duration-300 ease-out")}
          style={{ width: MAP_WIDTH, height: MAP_HEIGHT, transform: `translate3d(${tx}px, ${ty}px, 0) scale(${s})` }}
        >
          <Image
            src={MAP_IMAGE}
            alt="University of Sri Jayewardenepura campus map"
            width={MAP_WIDTH}
            height={MAP_HEIGHT}
            unoptimized
            preload
            draggable={false}
            className="pointer-events-none h-full w-full max-w-none"
          />
        </div>
      )}
      {fit > 0 && (
        // Stickers live in screen space (not inside the scaled map) so they and their labels stay sharp.
        <div className="pointer-events-none absolute inset-0 [&_button]:pointer-events-auto">
          {ordered.map((p) => (
            <Marker
              key={p.id}
              place={p}
              screenX={tx + p.x * MAP_WIDTH * s}
              screenY={ty + p.y * MAP_HEIGHT * s}
              animate={animate}
              px={p.category === "canteen" ? canteenPx : buildingPx}
              compact={p.category === "building" && !buildingStickers}
              active={p.id === selectedId}
              hovered={p.id === hoverId}
              showLabel={p.category === "canteen" ? showCanteenLabels : p.category === "hostel" ? view.zoom >= 1.4 : showBuildingLabels}
              onHover={setHoverId}
              onSelect={() => {
                if (suppressClick.current) return;
                onSelect(p);
              }}
            />
          ))}
        </div>
      )}

      <Legend />

      <div className="absolute bottom-3 right-3 z-20 flex flex-col overflow-hidden rounded-2xl border border-border bg-surface/95 shadow-[var(--shadow-raised)] backdrop-blur" onPointerDown={(e) => e.stopPropagation()}>
        <MapButton label="Zoom in" onClick={() => zoomAt(1.6)} disabled={view.zoom >= MAX_ZOOM}>
          <Plus className="h-4 w-4" />
        </MapButton>
        <MapButton label="Zoom out" onClick={() => zoomAt(1 / 1.6)} disabled={view.zoom <= MIN_ZOOM}>
          <Minus className="h-4 w-4" />
        </MapButton>
        <MapButton label="Reset the map" onClick={reset}>
          <Maximize2 className="h-4 w-4" />
        </MapButton>
      </div>

      {children}
    </div>
  );

  function rank(p: CampusPlace) {
    return p.category === "canteen" ? 2 : p.category === "building" ? 1 : 0;
  }
}

function Marker({
  place,
  screenX,
  screenY,
  animate,
  px,
  compact,
  active,
  hovered,
  showLabel,
  onHover,
  onSelect,
}: {
  place: CampusPlace;
  screenX: number;
  screenY: number;
  animate: boolean;
  px: number;
  compact?: boolean;
  active: boolean;
  hovered: boolean;
  showLabel: boolean;
  onHover: (id?: string) => void;
  onSelect: () => void;
}) {
  const color = CATEGORY_COLOR[place.category];
  const lifted = active || hovered;
  const label = (
    <span
      className={cn(
        "pointer-events-none mt-1 block w-max max-w-[220px] whitespace-nowrap rounded-full px-2.5 py-[3px] text-center font-display text-[11px] font-bold leading-tight tracking-[-0.01em] shadow-[0_2px_6px_rgba(15,29,58,0.18)] transition-opacity duration-200",
        "bg-white/95 text-[#0f1d3a]",
        showLabel || lifted ? "opacity-100" : "opacity-0",
      )}
      style={{ boxShadow: `inset 0 0 0 1.5px ${color}40, 0 2px 6px rgba(15,29,58,0.18)` }}
    >
      {place.name}
    </span>
  );

  // Pinned to its map spot in screen pixels; moves in step with the map's own transition.
  const anchorStyle: React.CSSProperties = {
    left: 0,
    top: 0,
    transform: `translate3d(${screenX}px, ${screenY}px, 0)`,
    transition: animate ? "transform 300ms ease-out" : undefined,
    zIndex: lifted ? 30 : undefined,
  };

  if (!place.interactive) {
    return (
      <div className="absolute h-0 w-0" style={anchorStyle} aria-hidden>
        <div className="absolute left-0 top-0 flex -translate-x-1/2 -translate-y-1/2 flex-col items-center">
          <span className="grid h-6 w-6 place-items-center rounded-full border-2 border-white text-white shadow-[0_2px_6px_rgba(15,29,58,0.25)]" style={{ background: color }}>
            <Home className="h-3 w-3" strokeWidth={2.6} />
          </span>
          {label}
        </div>
      </div>
    );
  }

  if (compact) {
    return (
      <div className="absolute h-0 w-0" style={anchorStyle}>
        <button
          type="button"
          onClick={onSelect}
          onPointerEnter={(e) => e.pointerType === "mouse" && onHover(place.id)}
          onPointerLeave={() => onHover(undefined)}
          onFocus={() => onHover(place.id)}
          onBlur={() => onHover(undefined)}
          aria-label={place.name}
          aria-pressed={active}
          className="group absolute left-0 top-0 grid h-6 w-6 -translate-x-1/2 -translate-y-1/2 cursor-pointer place-items-center rounded-full outline-none"
        >
          <span
            className="h-3 w-3 rounded-full border-2 border-white transition-transform duration-200 group-hover:scale-125"
            style={{ background: color, boxShadow: active ? `0 0 0 5px ${color}55, 0 1px 3px rgba(0,0,0,.3)` : `0 0 0 3px ${color}30, 0 1px 3px rgba(0,0,0,.25)` }}
          />
          <span className="pointer-events-none absolute left-1/2 top-full -translate-x-1/2">{label}</span>
        </button>
      </div>
    );
  }

  return (
    <div className="absolute h-0 w-0" style={anchorStyle}>
      <button
        type="button"
        onClick={onSelect}
        onPointerEnter={(e) => e.pointerType === "mouse" && onHover(place.id)}
        onPointerLeave={() => onHover(undefined)}
        onFocus={() => onHover(place.id)}
        onBlur={() => onHover(undefined)}
        aria-label={`${place.name}${place.category === "canteen" ? ", canteen" : ""}`}
        aria-pressed={active}
        className="group absolute left-0 top-0 flex cursor-pointer flex-col items-center rounded-xl outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)]"
        style={{ transform: `translate(-50%, ${-px * 0.82}px)` }}
      >
        <span
          className="relative flex items-end justify-center transition-transform duration-200 ease-out"
          style={{ width: px, height: px * 0.82, transform: lifted ? "translateY(-4px) scale(1.12)" : undefined }}
        >
          {place.sticker ? (
            <Image
              src={place.sticker}
              alt=""
              fill
              sizes="128px"
              unoptimized
              draggable={false}
              className="pointer-events-none object-contain object-bottom drop-shadow-[0_6px_6px_rgba(15,29,58,0.28)]"
            />
          ) : (
            <span
              className="mb-1 grid place-items-center rounded-2xl border-[3px] border-white text-white shadow-[0_6px_10px_rgba(15,29,58,0.3)]"
              style={{ width: px * 0.5, height: px * 0.5, background: `linear-gradient(160deg, #fbbf24, ${color} 60%, #d97706)` }}
            >
              <Utensils style={{ width: px * 0.24, height: px * 0.24 }} strokeWidth={2.4} />
            </span>
          )}
        </span>
        {/* Category indicator under the sticker. */}
        <span
          className={cn("relative -mt-1 rounded-full border-2 border-white transition-all duration-200", place.category === "canteen" ? "h-3 w-3" : "h-2.5 w-2.5")}
          style={{
            background: color,
            boxShadow: active ? `0 0 0 5px ${color}55, 0 1px 3px rgba(0,0,0,.3)` : `0 0 0 3px ${color}33, 0 1px 3px rgba(0,0,0,.25)`,
          }}
        />
        {place.category === "canteen" && <span className="pointer-events-none absolute bottom-[2px] h-3 w-3 animate-ping rounded-full opacity-40 group-hover:hidden" style={{ background: color, animationDuration: "2.4s" }} />}
        <span className="pointer-events-none absolute left-1/2 top-full -translate-x-1/2">{label}</span>
        <span className="sr-only">{place.name}</span>
      </button>
    </div>
  );
}

function Legend() {
  const items: [string, string][] = [
    ["Canteens", CATEGORY_COLOR.canteen],
    ["Buildings", CATEGORY_COLOR.building],
    ["Hostels", CATEGORY_COLOR.hostel],
  ];
  return (
    <div className="pointer-events-none absolute left-3 top-3 z-20 flex gap-1.5 rounded-full border border-border bg-surface/95 px-3 py-1.5 text-[11px] font-semibold text-text shadow-[var(--shadow)] backdrop-blur">
      {items.map(([name, color]) => (
        <span key={name} className="inline-flex items-center gap-1.5 pr-1.5">
          <span className="h-2.5 w-2.5 rounded-full border-2 border-white" style={{ background: color, boxShadow: `0 0 0 2px ${color}33` }} />
          {name}
        </span>
      ))}
    </div>
  );
}

function MapButton({ label, onClick, disabled, children }: { label: string; onClick: () => void; disabled?: boolean; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      disabled={disabled}
      className="grid h-10 w-10 place-items-center border-b border-border text-text transition-colors last:border-b-0 hover:bg-surface-2 disabled:opacity-35"
    >
      {children}
    </button>
  );
}
