import { readFileSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Zeitstempel des letzten Scraper-Exports als Build-Konstante (TODAY in
// lib/base.ts), damit Client-Bundles live.json nicht laden müssen.
const LIVE_GENERATED_AT: string =
  JSON.parse(readFileSync(path.join(process.cwd(), "lib/live.json"), "utf8")).generated_at ?? "";

// Alte Zielgruppen-URLs mit internen IDs (/r/CI) dauerhaft auf die
// sprechenden Slugs (/r/bank) umleiten; Slugs siehe PROVIDERS in lib/data.ts.
const PROVIDER_SLUGS: Record<string, string> = {
  CI: "bank",
  AM: "asset-manager",
  IF: "wertpapierinstitut",
  PI: "zahlungsinstitut",
  INS: "versicherung",
  OTH: "weitere-institute",
};

// Sicherheits-Header für alle Antworten. Die CSP erlaubt Inline-Skripte (Next.js,
// JSON-LD, DataFast-Queue) und die beiden Analyse-Dienste DataFast und Google
// Analytics, beide erst nach Einwilligung (components/cookie-consent.tsx);
// vercel.live für die Vercel-Toolbar.
const CSP = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "production" ? "" : " 'unsafe-eval'"} https://datafa.st https://www.googletagmanager.com https://vercel.live`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https:",
  "font-src 'self' data:",
  "connect-src 'self' https://datafa.st https://*.google-analytics.com https://*.analytics.google.com https://*.googletagmanager.com https://*.doubleclick.net https://www.google.com https://vercel.live wss://ws-us3.pusher.com",
  "frame-src https://vercel.live",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  // Nur in Produktion: lokal (http://localhost) würde Safari sonst CSS/JS per https nachladen.
  ...(process.env.NODE_ENV === "production" ? ["upgrade-insecure-requests"] : []),
].join("; ");

const SECURITY_HEADERS = [
  { key: "Content-Security-Policy", value: CSP },
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
];

const nextConfig: NextConfig = {
  env: { NEXT_PUBLIC_LIVE_GENERATED_AT: LIVE_GENERATED_AT },
  // Lokale Entwicklung auch über 127.0.0.1 und die LAN-IP (sonst blockt next dev das JS).
  allowedDevOrigins: ["127.0.0.1", "192.168.0.30"],
  // Dateien, die die LinkedIn-Slides zur Laufzeit lesen (Slides, PDF und Posten unter app/api/linkedin).
  outputFileTracingIncludes: {
    "/api/linkedin/**": ["./assets/fonts/**/*", "./public/authorities/**/*", "./app/icon.svg"],
  },
  async headers() {
    return [
      { source: "/:path*", headers: SECURITY_HEADERS },
      // Logos ändern sich selten: ohne Rückfrage aus dem Cache, damit sie sofort da sind.
      {
        source: "/authorities/:file*",
        headers: [{ key: "Cache-Control", value: "public, max-age=86400, stale-while-revalidate=604800" }],
      },
    ];
  },
  async redirects() {
    return Object.entries(PROVIDER_SLUGS).flatMap(([id, slug]) => [
      { source: `/r/${id}`, destination: `/r/${slug}`, permanent: true },
      { source: `/r/${id}/:path*`, destination: `/r/${slug}/:path*`, permanent: true },
    ]).concat([
      // Umbenennung „Sonstige“ → „Weitere Institute“ (13.11.2026).
      { source: "/r/sonstige", destination: "/r/weitere-institute", permanent: true },
      { source: "/r/sonstige/:path*", destination: "/r/weitere-institute/:path*", permanent: true },
    ]);
  },
};

export default nextConfig;
