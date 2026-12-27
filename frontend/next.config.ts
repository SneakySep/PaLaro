import type { NextConfig } from "next";

const isDevelopment = process.env.NODE_ENV === "development";

function configuredApiOrigin(): string | null {
  const raw = process.env.NEXT_PUBLIC_API_URL;
  if (!raw) return null;
  try {
    return new URL(raw).origin;
  } catch {
    return null;
  }
}

const apiOrigin = configuredApiOrigin();

const scriptSrc = [
  "'self'",
  "'unsafe-inline'",
  "https://challenges.cloudflare.com",
  ...(isDevelopment ? ["'unsafe-eval'"] : []),
];

const connectSrc = [
  "'self'",
  "https://challenges.cloudflare.com",
  ...(apiOrigin ? [apiOrigin] : []),
  ...(isDevelopment
    ? [
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "ws://localhost:3000",
        "ws://127.0.0.1:3000",
      ]
    : []),
];

// Next.js injects inline hydration scripts (and the theme bootstrap in the root
// layout), so inline script execution is allowed while external script sources
// stay restricted to self plus Cloudflare Turnstile. Production API calls are
// same-origin via Caddy; NEXT_PUBLIC_API_URL is added if it ever differs.
const contentSecurityPolicy = [
  "default-src 'self'",
  "base-uri 'self'",
  "object-src 'none'",
  "frame-ancestors 'none'",
  "form-action 'self'",
  `script-src ${scriptSrc.join(" ")}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https://challenges.cloudflare.com",
  "font-src 'self' data:",
  `connect-src ${connectSrc.join(" ")}`,
  "frame-src https://challenges.cloudflare.com",
  "worker-src 'self' blob:",
  "manifest-src 'self'",
  ...(isDevelopment ? [] : ["upgrade-insecure-requests"]),
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=()",
  },
];

const nextConfig: NextConfig = {
  output: "standalone",
  async headers() {
    return [
      {
        source: "/:path*",
        headers: securityHeaders,
      },
    ];
  },
  /* config options here */
  experimental: {
    agentUpgrade: "security",
    // Every app route sits behind the client-side auth gate in
    // src/app/(app)/layout.tsx, which withholds children until the session
    // resolves. Implicit instant-navigation validation can never render those
    // pages and reports them as "dropped from rendering", so validate only
    // routes that explicitly opt in with `export const instant = true`.
    instantInsights: {
      validationLevel: "manual-warning",
    },
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
