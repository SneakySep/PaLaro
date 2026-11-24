import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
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
