"use client";

import { CATEGORY_COLOR, MAP_HEIGHT, MAP_IMAGE, MAP_WIDTH, type CampusPlace } from "@/lib/campus-map/places";
import { cn } from "@/lib/utils";
import { Building2, Home, Maximize2, Minus, Plus, Tag, Tags, Utensils } from "lucide-react";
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
/** The campus on the artwork (px). */
/** Zoom used when the map moves to a selected place (`focusSelected`). */
const FOCUS_ZOOM = 2.2;

const CAMPUS = { x0: 60, y0: 120, x1: 3640, y1: 2240 };

/** On portrait screens the campus is too wide to fit legibly: start on the canteen-dense east side. */
const PORTRAIT = { x0: 1650, y0: 380, x1: 3600, y1: 2080 };

/**
 * Home page preview: the central campus, where the canteens, faculties and the library are, so
 * several named places are readable at once. Narrow frames take the canteen-dense middle of it.
 */
const PREVIEW = { x0: 1160, y0: 905, x1: 3680, y1: 1535 };
const PREVIEW_NARROW = { x0: 1550, y0: 950, x1: 3050, y1: 1512 };

/** Starting view: the whole campus fills the frame (zoom out further to see the full sheet). */
function homeView(w: number, h: number, preview = false): View {
  const f = Math.min(w / MAP_WIDTH, h / MAP_HEIGHT) || 1;
  if (preview) {
    const box = w < 640 ? PREVIEW_NARROW : PREVIEW;
    // Fit the box in the frame; the frame's ratio matches it, so little is added around it.
    const fitBox = Math.min(w / (box.x1 - box.x0), h / (box.y1 - box.y0));
    return { zoom: clamp(fitBox / f, MIN_ZOOM, MAX_ZOOM), cx: (box.x0 + box.x1) / 2 / MAP_WIDTH, cy: (box.y0 + box.y1) / 2 / MAP_HEIGHT };
  }
  const box = w < h ? PORTRAIT : CAMPUS;
  let fitBox = Math.min(w / (box.x1 - box.x0), h / (box.y1 - box.y0)) * 0.96;
  if (w < h) fitBox = Math.max(fitBox, h / MAP_HEIGHT); // portrait: fill the frame's height
  return {
    zoom: clamp(fitBox / f, MIN_ZOOM, MAX_ZOOM),
    cx: (box.x0 + box.x1) / 2 / MAP_WIDTH,
    cy: (box.y0 + box.y1) / 2 / MAP_HEIGHT,
  };
}

/**
 * The illustrated campus map: one piece of artwork (buildings, canteens, hostels, roads and
 * grounds drawn together) as a pannable, zoomable world. React adds only the names and the click
 * areas, placed by normalised coordinates, so they stay on their buildings at any zoom, size or
 * orientation. The view is kept as zoom + map-centre, so resizing the window
 * keeps what the user was looking at.
 */
export function CampusWorldMap({
  places,
  selectedId,
  onSelect,
  preview = false,
  focusSelected = false,
  children,
}: {
  places: CampusPlace[];
  selectedId?: string;
  onSelect?: (place: CampusPlace) => void;
  /**
   * A still, framed view for the home page: no panning, zooming, controls or click areas, and the
   * page scrolls over it. The caller puts its own link on top.
   */
  preview?: boolean;
  /** Move to (and zoom in on) the selected place whenever it changes, e.g. a rider's pickup. */
  focusSelected?: boolean;
  /** Overlays inside the map frame (the info panel). */
  children?: React.ReactNode;
}) {
  const frameRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState<View>(FIT);
  const [animate, setAnimate] = useState(false);
  const [hoverId, setHoverId] = useState<string>();
  const [namesHidden, setNamesHidden] = useState(false);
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
        setView(clampView(homeView(el.clientWidth, el.clientHeight, preview)));
      } else if (preview) {
        // The preview has no controls, so it always shows its framing for the current size.
        setView(clampView(homeView(el.clientWidth, el.clientHeight, true)));
      } else {
        setView((v) => clampView(v));
      }
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [clampView, preview]);

  // Centre the selected place once the frame has a size, and again whenever the selection changes
  // (adjusting state while rendering, as React recommends, rather than in an effect).
  const focusTarget = focusSelected && size.w > 0 && size.h > 0 ? places.find((p) => p.id === selectedId) : undefined;
  const [focusedId, setFocusedId] = useState<string>();
  if (focusTarget && focusTarget.id !== focusedId) {
    setFocusedId(focusTarget.id);
    const f = Math.min(size.w / MAP_WIDTH, size.h / MAP_HEIGHT) || 1;
    const zoom = clamp(Math.max(view.zoom, FOCUS_ZOOM), MIN_ZOOM, MAX_ZOOM);
    const halfW = size.w / (2 * MAP_WIDTH * f * zoom);
    const halfH = size.h / (2 * MAP_HEIGHT * f * zoom);
    setAnimate(true);
    setView({
      zoom,
      cx: halfW >= 0.5 ? 0.5 : clamp(focusTarget.x, halfW, 1 - halfW),
      cy: halfH >= 0.5 ? 0.5 : clamp(focusTarget.y, halfH, 1 - halfH),
    });
  } else if (!focusTarget && focusedId && focusSelected && !selectedId) {
    setFocusedId(undefined);
  }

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
    if (!el || preview) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0012)), e.clientX - r.left, e.clientY - r.top, false);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt, preview]);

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

  const small = size.w < 640;
  // Canteens are always named; building names appear as you zoom in, so the map stays readable.
  const showBuildingLabels = view.zoom >= (small ? 1.9 : 1.45);
  // Roughly the on-screen size of a sticker in the artwork, so the whole building is the click area.
  const hitPx = clamp(150 * s, 26, 170);

  // Lower places draw on top, canteens above buildings.
  const ordered = [...places].sort((a, b) => rank(a) - rank(b) || a.y - b.y);

  // Label placement: canteens first, then hostels, then buildings. A label that would overlap one
  // already placed is tried above its building, and otherwise waits for more zoom (a dot shows).
  const placement = new Map<string, "below" | "above" | "hidden">();
  {
    const boxes: { x0: number; y0: number; x1: number; y1: number }[] = [];
    const priority = (p: CampusPlace) => (p.id === selectedId ? 0 : p.category === "canteen" ? 1 : p.category === "hostel" ? 2 : 3);
    // In the preview a label cut by the frame edge is dropped rather than shown half off the map.
    // The bottom-right corner is kept clear for the home page's "View full campus map" button (sm and up).
    const outside = (b: { x0: number; y0: number; x1: number; y1: number }) =>
      preview &&
      (b.x0 < 4 || b.y0 < 4 || b.x1 > size.w - 4 || b.y1 > size.h - 4 || (!small && b.x1 > size.w - 260 && b.y1 > size.h - 66));
    const hit = (b: { x0: number; y0: number; x1: number; y1: number }) =>
      outside(b) || boxes.some((o) => b.x0 < o.x1 && b.x1 > o.x0 && b.y0 < o.y1 && b.y1 > o.y0);
    for (const p of [...places].sort((a, b) => priority(a) - priority(b))) {
      if (namesHidden || (p.category === "building" && !showBuildingLabels && p.id !== selectedId)) {
        placement.set(p.id, "hidden");
        continue;
      }
      const sx = tx + p.x * MAP_WIDTH * s;
      const sy = ty + p.y * MAP_HEIGHT * s;
      const w = Math.min(300, p.name.length * (p.category === "canteen" ? 6.9 : 6.3) + 34);
      const h = 24;
      const off = p.interactive ? hitPx / 2 + 4 : -h / 2;
      const below = { x0: sx - w / 2 - 3, y0: sy + off - 2, x1: sx + w / 2 + 3, y1: sy + off + h + 2 };
      const above = { x0: below.x0, y0: sy - off - h - 2, x1: below.x1, y1: sy - off + 2 };
      if (!hit(below)) {
        boxes.push(below);
        placement.set(p.id, "below");
      } else if (p.interactive && !hit(above)) {
        boxes.push(above);
        placement.set(p.id, "above");
      } else {
        // On wide screens canteen names always show; on phones a crowded one waits for zoom (its orange dot shows).
        const keep = p.category === "canteen" && !small && !outside(below);
        placement.set(p.id, keep ? "below" : "hidden");
        if (keep) boxes.push(below);
      }
    }
  }

  const gestures = preview
    ? { role: "img", "aria-label": "Map of the University of Sri Jayewardenepura campus with its canteens and buildings" }
    : {
        onPointerDown,
        onPointerMove,
        onPointerUp,
        onPointerCancel: onPointerUp,
        onDoubleClick: (e: React.MouseEvent) => {
          const r = e.currentTarget.getBoundingClientRect();
          zoomAt(1.8, e.clientX - r.left, e.clientY - r.top);
        },
        role: "application",
        "aria-label": "Illustrated campus map. Drag to move, scroll or pinch to zoom.",
      };

  return (
    <div
      ref={frameRef}
      className={cn(
        "relative h-full w-full select-none overflow-hidden bg-[#5f9a4f]",
        !preview && "cursor-grab touch-none active:cursor-grabbing",
      )}
      {...gestures}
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
            preload={!preview}
            loading={preview ? "lazy" : undefined}
            draggable={false}
            className="pointer-events-none h-full w-full max-w-none"
          />
        </div>
      )}
      {fit > 0 && (
        // Labels live in screen space (not inside the scaled artwork) so the text stays sharp.
        <div
          className={cn("pointer-events-none absolute inset-0", !preview && "[&_button]:pointer-events-auto")}
          inert={preview}
          aria-hidden={preview || undefined}
        >
          {ordered.map((p) => (
            <Marker
              key={p.id}
              place={p}
              screenX={tx + p.x * MAP_WIDTH * s}
              screenY={ty + p.y * MAP_HEIGHT * s}
              animate={animate}
              hitPx={hitPx}
              active={p.id === selectedId}
              hovered={p.id === hoverId}
              labelAt={placement.get(p.id) ?? "hidden"}
              bare={namesHidden}
              onHover={setHoverId}
              onSelect={() => {
                if (suppressClick.current) return;
                onSelect?.(p);
              }}
            />
          ))}
        </div>
      )}

      {!preview && <Legend />}

      {!preview && (
      <div className="absolute bottom-3 right-3 z-20 flex flex-col overflow-hidden rounded-2xl border border-border bg-surface/95 shadow-[var(--shadow-raised)] backdrop-blur" onPointerDown={(e) => e.stopPropagation()}>
        <MapButton label={namesHidden ? "Show place names" : "Hide place names"} onClick={() => setNamesHidden((v) => !v)} pressed={namesHidden}>
          {namesHidden ? <Tag className="h-4 w-4" /> : <Tags className="h-4 w-4" />}
        </MapButton>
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
      )}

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
  hitPx,
  active,
  hovered,
  labelAt,
  bare = false,
  onHover,
  onSelect,
}: {
  place: CampusPlace;
  screenX: number;
  screenY: number;
  animate: boolean;
  hitPx: number;
  active: boolean;
  hovered: boolean;
  labelAt: "below" | "above" | "hidden";
  /** Names switched off: no labels or dots, only the click area (hover still names the place). */
  bare?: boolean;
  onHover: (id?: string) => void;
  onSelect: () => void;
}) {
  const color = CATEGORY_COLOR[place.category];
  const lifted = active || hovered;
  const showLabel = labelAt !== "hidden";
  const canteen = place.category === "canteen";
  const Icon = canteen ? Utensils : place.category === "hostel" ? Home : Building2;

  // Pinned to its map spot in screen pixels; moves in step with the artwork's own transition.
  const anchorStyle: React.CSSProperties = {
    left: 0,
    top: 0,
    transform: `translate3d(${screenX}px, ${screenY}px, 0)`,
    transition: animate ? "transform 300ms ease-out" : undefined,
    zIndex: lifted ? 30 : canteen ? 20 : 10,
  };

  const label = (
    <span
      className={cn(
        "pointer-events-none flex w-max max-w-[300px] items-center gap-1.5 whitespace-nowrap rounded-full py-[3px] pl-[3px] pr-2.5 font-display font-bold leading-tight tracking-[-0.01em] transition-all duration-200",
        canteen ? "text-[12px]" : "text-[11px]",
        canteen ? "text-white" : "bg-white/95 text-[#0f1d3a]",
        lifted && "scale-105",
      )}
      style={{
        background: canteen ? color : undefined,
        boxShadow: canteen
          ? `0 0 0 2px #fff, 0 4px 10px -2px ${color}aa`
          : `inset 0 0 0 1.5px ${color}55, 0 3px 8px -2px rgba(15,29,58,0.3)`,
        outline: active ? `3px solid ${color}55` : undefined,
        outlineOffset: 2,
      }}
    >
      <span
        className="grid h-[18px] w-[18px] shrink-0 place-items-center rounded-full"
        style={{ background: canteen ? "#fff" : color, color: canteen ? color : "#fff" }}
      >
        <Icon className="h-[11px] w-[11px]" strokeWidth={2.6} />
      </span>
      {place.name}
    </span>
  );

  if (!place.interactive) {
    if (!showLabel) return null;
    return (
      <div className="absolute h-0 w-0" style={anchorStyle} aria-hidden>
        <div className="absolute left-0 top-0 -translate-x-1/2 -translate-y-1/2 opacity-95">{label}</div>
      </div>
    );
  }

  return (
    <div className="absolute h-0 w-0" style={anchorStyle}>
      {/* Click area over the building in the artwork. */}
      <button
        type="button"
        onClick={onSelect}
        onPointerEnter={(e) => e.pointerType === "mouse" && onHover(place.id)}
        onPointerLeave={() => onHover(undefined)}
        onFocus={() => onHover(place.id)}
        onBlur={() => onHover(undefined)}
        aria-label={`${place.name}${canteen ? ", canteen" : ""}`}
        aria-pressed={active}
        className="group absolute left-0 top-0 -translate-x-1/2 -translate-y-1/2 cursor-pointer rounded-full outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)]"
        style={{ width: hitPx, height: hitPx }}
      >
        <span
          className={cn("absolute inset-0 rounded-full border-2 transition-all duration-200", lifted ? "opacity-100" : "opacity-0")}
          style={{ borderColor: color, background: `${color}22`, boxShadow: `0 0 0 4px ${color}22` }}
        />
        <span
          className={cn(
            "absolute left-1/2 -translate-x-1/2 transition-opacity duration-200",
            showLabel || lifted ? "opacity-100" : "opacity-0",
          )}
          style={labelAt === "above" ? { bottom: hitPx + 4 } : { top: hitPx + 4 }}
        >
          {label}
        </span>
        {!showLabel && !lifted && !bare && (
          <span
            className={cn(
              // pointer-events-none: the dot vanishes on focus, and a press that starts on it would lose its click.
              "pointer-events-none absolute left-1/2 top-1/2 grid -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-2 border-white text-white",
              canteen ? "h-5 w-5" : "h-2.5 w-2.5",
            )}
            style={{ background: color, boxShadow: `0 0 0 2px ${color}33, 0 2px 4px rgba(0,0,0,.25)` }}
          >
            {canteen && <Utensils className="h-2.5 w-2.5" strokeWidth={2.8} />}
          </span>
        )}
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

function MapButton({
  label,
  onClick,
  disabled,
  pressed,
  children,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  pressed?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      disabled={disabled}
      aria-pressed={pressed}
      className={cn(
        "grid h-10 w-10 place-items-center border-b border-border text-text transition-colors last:border-b-0 hover:bg-surface-2 disabled:opacity-35",
        pressed && "bg-brand-soft text-brand",
      )}
    >
      {children}
    </button>
  );
}
