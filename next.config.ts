import type { NextConfig } from "next";

// Food photos uploaded through the Flask API are stored as "/media/menu/<file>".
// Proxy that path to Flask so <Image> can load them from this site.
const API_ORIGIN = (() => {
  try {
    return new URL(process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5000/api").origin;
  } catch {
    return "http://localhost:5000";
  }
})();

// A production deployment must talk to the real API, never the browser mock
// database. Set JEATS_REQUIRE_LIVE_API=true in the production build settings
// and the build stops if mock mode would be on (it is on unless
// NEXT_PUBLIC_USE_MOCKS=false).
if (process.env.JEATS_REQUIRE_LIVE_API === "true" && process.env.NEXT_PUBLIC_USE_MOCKS !== "false") {
  throw new Error(
    "JEATS_REQUIRE_LIVE_API=true but NEXT_PUBLIC_USE_MOCKS is not \"false\": this build would use mock data. " +
      "Set NEXT_PUBLIC_USE_MOCKS=false and NEXT_PUBLIC_API_URL for production.",
  );
}

// Security headers for every page (live tracking roadmap, Phase 0).
// The Content-Security-Policy is REPORT-ONLY for now: browsers log what it
// would block (in the console) without blocking anything. Once a week of
// real use shows no violations, rename the header to Content-Security-Policy.
const isDev = process.env.NODE_ENV === "development";
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https://images.unsplash.com",
  "font-src 'self' data:",
  `connect-src 'self' ${API_ORIGIN}${isDev ? " ws: http://localhost:*" : ""}`,
  "worker-src 'self' blob:",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy-Report-Only", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "geolocation=(self), camera=(), microphone=(self)" /* microphone: Joe voice input */ },
];

const nextConfig: NextConfig = {
  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      // The service worker (phone notifications) must never be served stale.
      { source: "/sw.js", headers: [{ key: "Cache-Control", value: "no-cache, no-store, must-revalidate" }] },
    ];
  },
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "images.unsplash.com",
      },
    ],
  },
  async rewrites() {
    return [{ source: "/media/:path*", destination: `${API_ORIGIN}/api/media/:path*` }];
  },
};

export default nextConfig;
