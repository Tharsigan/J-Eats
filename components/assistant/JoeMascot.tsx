import joeFull from "@/public/images/joe/joe-full.webp";
import joeHead from "@/public/images/joe/joe-head.webp";
import type { JoeState } from "@/lib/types";
import { cn } from "@/lib/utils";
import Image from "next/image";

/**
 * Joe, the official J-Eats AI mascot: the approved character art (white robot,
 * green chef hat, blue J-Eats apron) with a live, glowing cyan face drawn over
 * the visor. The art never changes; only the face and a few light effects do,
 * so Joe looks the same on every page.
 *
 * - variant "head": the head and hat, for small places (launcher, chat header,
 *   typing indicator). 15 KB.
 * - variant "full": the whole character holding the cloche, for welcome
 *   screens and the Home page. 65 KB.
 *
 * Motion is CSS transforms and opacity only (no JS timers, no library), and it
 * stops for people who ask for reduced motion. To change the character art,
 * replace the two images in public/images/joe/ and update VISOR below.
 */
export type { JoeState };

/** Where the visor's centre is in each image (pixels), and the art's scale against the source cut-out. */
const VISOR = {
  full: { cx: 319.6, cy: 240.6, s: 0.6469, img: joeFull },
  head: { cx: 127.1, cy: 176.4, s: 0.4741, img: joeHead },
} as const;
/** Joe's head is turned a little: the face follows the visor. */
const TILT = 13;
/** Eye and mouth centres in visor units (source pixels), measured on the approved art. */
const EYE_L = { x: -76, y: -13 };
const EYE_R = { x: 88, y: -14 };
const MOUTH = { x: 6, y: 36 };
const CYAN = "#62f3ff";

const CSS = `
.joe-m{--glow:${CYAN}}
.joe-m .body{transform-origin:50% 100%}
.joe-m.s-idle .body,.joe-m.s-talking .body,.joe-m.s-recommending .body{animation:jm-float 3.6s ease-in-out infinite}
.joe-m.s-welcome .body{animation:jm-wave 1.4s ease-in-out 2}
.joe-m.s-happy .body{animation:jm-hop .7s ease-out 1}
.joe-m.s-celebrating .body{animation:jm-hop .6s ease-out 3}
.joe-m.s-error .body{animation:jm-shake .5s ease-in-out 1}
.joe-m.s-confused .body{animation:jm-tilt 1.8s ease-in-out infinite}
.joe-m .blink{animation:jm-blink 5s infinite;transform-box:fill-box;transform-origin:center}
.joe-m .talk{animation:jm-talk .28s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}
.joe-m .dot{animation:jm-dot 1.2s ease-in-out infinite;opacity:.3}
.joe-m .dot:nth-child(2){animation-delay:.2s}.joe-m .dot:nth-child(3){animation-delay:.4s}
.joe-m .pop{animation:jm-pop 1.4s ease-out infinite;transform-box:fill-box;transform-origin:center}
.joe-m .pop:nth-child(2n){animation-delay:.35s}.joe-m .pop:nth-child(3n){animation-delay:.7s}
.joe-m .twinkle{animation:jm-twinkle 1.6s ease-in-out infinite;transform-box:fill-box;transform-origin:center}
.joe-m .face{transition:opacity .2s}
@keyframes jm-float{0%,100%{transform:translateY(0)}50%{transform:translateY(-1.5%)}}
@keyframes jm-wave{0%,100%{transform:rotate(0)}25%{transform:rotate(-3deg)}75%{transform:rotate(3deg)}}
@keyframes jm-hop{0%,100%{transform:translateY(0)}40%{transform:translateY(-5%)}}
@keyframes jm-shake{0%,100%{transform:translateX(0)}25%{transform:translateX(-2%)}75%{transform:translateX(2%)}}
@keyframes jm-tilt{0%,100%{transform:rotate(0)}50%{transform:rotate(-4deg)}}
@keyframes jm-blink{0%,93%,100%{transform:scaleY(1)}96%{transform:scaleY(.1)}}
@keyframes jm-talk{from{transform:scaleY(.35)}to{transform:scaleY(1)}}
@keyframes jm-dot{0%,100%{opacity:.3}50%{opacity:1}}
@keyframes jm-pop{0%{transform:scale(.3);opacity:0}30%{opacity:1}100%{transform:scale(1.15) translateY(-12px);opacity:0}}
@keyframes jm-twinkle{0%,100%{transform:scale(.7);opacity:.5}50%{transform:scale(1.1);opacity:1}}
@media (prefers-reduced-motion:reduce){.joe-m *{animation:none!important;transition:none!important}}
`;

/** A cyan stroke with a soft halo (a wide faint stroke under it: cheaper than an SVG blur filter). */
function Glow({ d, w = 14, fill }: { d: string; w?: number; fill?: boolean }) {
  return (
    <>
      <path d={d} stroke={CYAN} strokeOpacity={0.28} strokeWidth={w * 2.4} strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <path d={d} stroke={CYAN} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" fill={fill ? CYAN : "none"} />
    </>
  );
}

function OpenEye({ x, y, look = { x: 0, y: 0 }, small }: { x: number; y: number; look?: { x: number; y: number }; small?: boolean }) {
  const w = small ? 26 : 34;
  const h = small ? 36 : 50;
  return (
    <g transform={`translate(${x + look.x} ${y + look.y})`}>
      <g className="blink">
        <rect x={-w / 2 - 8} y={-h / 2 - 8} width={w + 16} height={h + 16} rx={(w + 16) / 2} fill={CYAN} opacity={0.22} />
        <rect x={-w / 2} y={-h / 2} width={w} height={h} rx={w / 2} fill={CYAN} />
      </g>
    </g>
  );
}

function HappyEye({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <Glow d="M-38 12 Q0 -32 38 12" w={16} />
    </g>
  );
}

function StarEye({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <g className="twinkle">
        <path d="M0 -36 L10 -10 L36 0 L10 10 L0 36 L-10 10 L-36 0 L-10 -10 Z" fill={CYAN} />
        <circle r="36" fill={CYAN} opacity={0.18} />
      </g>
    </g>
  );
}

function Face({ state }: { state: JoeState }) {
  const m = `translate(${MOUTH.x} ${MOUTH.y})`;
  switch (state) {
    case "welcome":
    case "happy":
      return (
        <>
          <HappyEye {...EYE_L} />
          <HappyEye {...EYE_R} />
          <g transform={m}>
            <Glow d="M-36 -6 Q0 32 36 -6" w={16} />
          </g>
        </>
      );
    case "celebrating":
      return (
        <>
          <HappyEye {...EYE_L} />
          <HappyEye {...EYE_R} />
          <g transform={m}>
            <Glow d="M-40 -10 Q0 44 40 -10 Z" w={12} fill />
          </g>
        </>
      );
    case "recommending":
      return (
        <>
          <StarEye {...EYE_L} />
          <StarEye {...EYE_R} />
          <g transform={m}>
            <Glow d="M-36 -6 Q0 32 36 -6" w={16} />
          </g>
        </>
      );
    case "thinking":
      return (
        <>
          <OpenEye {...EYE_L} look={{ x: 12, y: -10 }} />
          <OpenEye {...EYE_R} look={{ x: 12, y: -10 }} />
          <g transform={m}>
            <Glow d="M-14 4 H18" />
          </g>
        </>
      );
    case "talking":
      return (
        <>
          <OpenEye {...EYE_L} />
          <OpenEye {...EYE_R} />
          <g transform={m}>
            <g className="talk">
              <ellipse rx="26" ry="18" fill={CYAN} opacity={0.25} />
              <ellipse rx="18" ry="12" fill={CYAN} />
            </g>
          </g>
        </>
      );
    case "confused":
      return (
        <>
          <OpenEye {...EYE_L} />
          <g transform={`translate(${EYE_R.x} ${EYE_R.y})`}>
            <Glow d="M-22 4 L22 -6" />
          </g>
          <g transform={m}>
            <Glow d="M-30 4 q10 -12 20 0 t20 0 t20 0" w={11} />
          </g>
        </>
      );
    case "error":
      return (
        <>
          <g transform={`translate(${EYE_L.x} ${EYE_L.y})`}>
            <Glow d="M-26 -8 Q0 14 26 -8" />
          </g>
          <g transform={`translate(${EYE_R.x} ${EYE_R.y})`}>
            <Glow d="M-26 -8 Q0 14 26 -8" />
          </g>
          <g transform={m}>
            <Glow d="M-24 12 Q0 -10 24 12" />
          </g>
        </>
      );
    default: // idle
      return (
        <>
          <OpenEye {...EYE_L} />
          <OpenEye {...EYE_R} />
          <g transform={m}>
            <Glow d="M-34 -4 Q0 28 34 -4" w={16} />
          </g>
        </>
      );
  }
}

/** Light effects around Joe's head, in source pixels from the visor centre (not tilted). */
function Extras({ state }: { state: JoeState }) {
  if (state === "thinking")
    return (
      <g fill={CYAN}>
        <circle className="dot" cx="185" cy="-170" r="14" />
        <circle className="dot" cx="225" cy="-205" r="17" />
        <circle className="dot" cx="270" cy="-245" r="20" />
      </g>
    );
  if (state === "confused")
    return (
      <text x="190" y="-150" fontSize="120" fontWeight="800" fill={CYAN} fontFamily="system-ui, sans-serif" className="twinkle">
        ?
      </text>
    );
  if (state === "error")
    return <path d="M215 -150 q-18 30 0 42 q18 -12 0 -42 Z" fill={CYAN} opacity={0.9} />;
  if (state === "celebrating" || state === "happy")
    return (
      <g>
        {[
          [-250, -190, "#7ed957"],
          [230, -210, CYAN],
          [-210, -290, "#ffd166"],
          [270, -100, "#7ed957"],
          [-290, -60, CYAN],
          [180, -300, "#ffd166"],
        ]
          .slice(0, state === "happy" ? 3 : 6)
          .map(([x, y, c], i) => (
            <path key={i} className="pop" transform={`translate(${x} ${y})`} d="M0 -22 L6 -6 L22 0 L6 6 L0 22 L-6 6 L-22 0 L-6 -6 Z" fill={c as string} />
          ))}
      </g>
    );
  if (state === "recommending")
    return (
      <g>
        <path className="twinkle" transform="translate(300 -60)" d="M0 -26 L7 -7 L26 0 L7 7 L0 26 L-7 7 L-26 0 L-7 -7 Z" fill="#ffd166" />
        <path className="twinkle" transform="translate(-280 -150)" d="M0 -18 L5 -5 L18 0 L5 5 L0 18 L-5 5 L-18 0 L-5 -5 Z" fill={CYAN} />
      </g>
    );
  return null;
}

const LABEL: Record<JoeState, string> = {
  idle: "Joe",
  welcome: "Joe waving hello",
  thinking: "Joe thinking",
  talking: "Joe talking",
  happy: "Joe smiling",
  celebrating: "Joe celebrating",
  recommending: "Joe recommending food",
  confused: "Joe confused",
  error: "Joe looking worried",
};

export function JoeMascot({
  state = "idle",
  variant = "head",
  size = 40,
  priority,
  decorative,
  className,
}: {
  state?: JoeState;
  variant?: "head" | "full";
  /** Width in CSS pixels. */
  size?: number;
  /** Load the image early (only for Joe above the fold). */
  priority?: boolean;
  /** True when a visible text label already names Joe. */
  decorative?: boolean;
  className?: string;
}) {
  const v = VISOR[variant];
  const { width: w, height: h } = v.img;
  return (
    <span
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : LABEL[state]}
      aria-hidden={decorative || undefined}
      className={cn("joe-m relative inline-block shrink-0 select-none", `s-${state}`, className)}
      style={{ width: size, height: (size * h) / w }}
    >
      <style>{CSS}</style>
      <span className="body absolute inset-0">
        <Image
          src={v.img}
          alt=""
          fill
          priority={priority}
          sizes={`${Math.ceil(size)}px`}
          draggable={false}
          className="pointer-events-none object-contain"
        />
        <svg viewBox={`0 0 ${w} ${h}`} className="absolute inset-0 h-full w-full overflow-visible" aria-hidden>
          <g className="face" transform={`translate(${v.cx} ${v.cy}) rotate(${TILT}) scale(${v.s})`}>
            <Face state={state} />
          </g>
          <g transform={`translate(${v.cx} ${v.cy}) scale(${v.s})`}>
            <Extras state={state} />
          </g>
        </svg>
      </span>
    </span>
  );
}
