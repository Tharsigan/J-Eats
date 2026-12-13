import type { JoeMood } from "@/lib/stores/assistant";
import { cn } from "@/lib/utils";

/**
 * Joe's face: a small animated SVG chef. Pure SVG and CSS (no image file, no
 * library), so swapping in a drawn character later means changing only this
 * component. Motion stops for people who ask for reduced motion.
 *
 * Moods: idle (floats and blinks), greeting (waves), thinking (looks up, dots),
 * responding (talks), success (happy eyes, bounce), error (worried, small shake).
 */
const CSS = `
.joe-av{overflow:visible}
.joe-av .float{animation:joe-float 3.2s ease-in-out infinite;transform-origin:50% 60%}
.joe-av .eye{animation:joe-blink 4.6s infinite;transform-box:fill-box;transform-origin:center}
.joe-av.m-greeting .hand{animation:joe-wave 1.1s ease-in-out 2;transform-box:fill-box;transform-origin:20% 90%}
.joe-av.m-thinking .dot{animation:joe-dot 1.2s ease-in-out infinite;opacity:.25}
.joe-av.m-thinking .dot:nth-child(2){animation-delay:.2s}
.joe-av.m-thinking .dot:nth-child(3){animation-delay:.4s}
.joe-av.m-thinking .pupils{transform:translate(1.4px,-1.6px);transition:transform .3s}
.joe-av.m-responding .mouth-talk{animation:joe-talk .32s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center top}
.joe-av.m-success .float{animation:joe-bounce .6s ease-out 2}
.joe-av.m-success .spark{animation:joe-spark 1s ease-out 2;transform-box:fill-box;transform-origin:center}
.joe-av.m-error .float{animation:joe-shake .45s ease-in-out 2}
@keyframes joe-float{0%,100%{transform:translateY(0)}50%{transform:translateY(-1.5px)}}
@keyframes joe-blink{0%,92%,100%{transform:scaleY(1)}95%{transform:scaleY(.1)}}
@keyframes joe-wave{0%,100%{transform:rotate(0)}25%{transform:rotate(-22deg)}75%{transform:rotate(18deg)}}
@keyframes joe-dot{0%,100%{opacity:.25}50%{opacity:1}}
@keyframes joe-talk{from{transform:scaleY(.35)}to{transform:scaleY(1)}}
@keyframes joe-bounce{0%,100%{transform:translateY(0)}40%{transform:translateY(-4px)}}
@keyframes joe-spark{0%{transform:scale(.2);opacity:0}50%{opacity:1}100%{transform:scale(1.2);opacity:0}}
@keyframes joe-shake{0%,100%{transform:translateX(0)}25%{transform:translateX(-1.5px)}75%{transform:translateX(1.5px)}}
@media (prefers-reduced-motion:reduce){.joe-av *{animation:none!important;transition:none!important}}
`;

export function JoeAvatar({ mood = "idle", size = 40, className }: { mood?: JoeMood; size?: number; className?: string }) {
  const happy = mood === "success";
  const worried = mood === "error";
  return (
    <svg
      viewBox="0 0 48 48"
      width={size}
      height={size}
      role="img"
      aria-label={`Joe (${mood})`}
      className={cn("joe-av shrink-0", `m-${mood}`, className)}
    >
      <style>{CSS}</style>
      <g className="float">
        {/* head */}
        <circle cx="24" cy="27" r="17" fill="#45c46c" />
        <ellipse cx="24" cy="31" rx="12" ry="9" fill="#6fd68d" opacity=".55" />
        {/* chef hat */}
        <path
          d="M13 15c-3.5 0-5-4-2.4-6.2C12 7 14.5 7.3 15.6 8.4 16.4 5 19.8 3 24 3s7.6 2 8.4 5.4c1.1-1.1 3.6-1.4 5 .4C40 11 38.5 15 35 15z"
          fill="#fff"
        />
        <rect x="14" y="13.5" width="20" height="5" rx="2" fill="#f1f5f2" />
        {/* brows */}
        <path
          d={worried ? "M15 22.2l5-1.8M33 22.2l-5-1.8" : "M15.5 21.2q2.5-1.6 5 0M27.5 21.2q2.5-1.6 5 0"}
          stroke="#06200f"
          strokeWidth="1.4"
          strokeLinecap="round"
          fill="none"
        />
        {/* eyes */}
        {happy ? (
          <path d="M16 26q2-2.6 4 0M28 26q2-2.6 4 0" stroke="#06200f" strokeWidth="1.8" strokeLinecap="round" fill="none" />
        ) : (
          <g className="pupils">
            <ellipse className="eye" cx="18" cy="25.5" rx="2" ry="2.4" fill="#06200f" />
            <ellipse className="eye" cx="30" cy="25.5" rx="2" ry="2.4" fill="#06200f" />
          </g>
        )}
        {/* cheeks */}
        <circle cx="13.5" cy="30" r="2" fill="#ffb4a2" opacity=".7" />
        <circle cx="34.5" cy="30" r="2" fill="#ffb4a2" opacity=".7" />
        {/* mouth */}
        {mood === "responding" ? (
          <ellipse className="mouth-talk" cx="24" cy="33" rx="3" ry="2.4" fill="#06200f" />
        ) : worried ? (
          <path d="M20 35q4-2.6 8 0" stroke="#06200f" strokeWidth="1.7" strokeLinecap="round" fill="none" />
        ) : mood === "thinking" ? (
          <path d="M21.5 33.5h5" stroke="#06200f" strokeWidth="1.7" strokeLinecap="round" />
        ) : (
          <path
            d={happy ? "M18.5 31.5q5.5 6 11 0z" : "M19.5 32q4.5 4 9 0"}
            stroke="#06200f"
            strokeWidth="1.7"
            strokeLinecap="round"
            fill={happy ? "#06200f" : "none"}
          />
        )}
        {/* waving hand */}
        {mood === "greeting" && <circle className="hand" cx="42" cy="34" r="4" fill="#45c46c" stroke="#06200f" strokeWidth="1" />}
      </g>
      {mood === "thinking" && (
        <g fill="#8fe3a8">
          <circle className="dot" cx="38" cy="8" r="1.8" />
          <circle className="dot" cx="42.5" cy="5" r="1.8" />
          <circle className="dot" cx="46.5" cy="2" r="1.8" />
        </g>
      )}
      {happy && (
        <g className="spark" fill="#ffd166">
          <path d="M42 8l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1z" />
          <path d="M5 12l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z" />
        </g>
      )}
    </svg>
  );
}
