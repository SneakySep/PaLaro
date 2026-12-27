/**
 * Routes that never require a session.
 *
 * Shared by the proxy (which only sees a cookie) and the client auth probe
 * (which should not call `/auth/me` on marketing pages for signed-out
 * visitors). Keep this list in sync when adding a public page.
 */
const EXACT_PUBLIC_PATHS = new Set([
  "/",
  "/pricing",
  "/legal",
  "/manifest.webmanifest",
]);

const PUBLIC_PREFIXES = [
  "/pricing/",
  "/legal/",
  "/login",
  "/signup",
  "/verify-email",
  "/forgot-password",
  "/reset-password",
  "/activate",
];

export function isPublicPath(pathname: string): boolean {
  if (EXACT_PUBLIC_PATHS.has(pathname)) return true;
  return PUBLIC_PREFIXES.some((prefix) => {
    const childPrefix = prefix.endsWith("/") ? prefix : `${prefix}/`;
    return pathname === prefix || pathname.startsWith(childPrefix);
  });
}

/** Where a signed-in visitor should land by default. */
export const APP_HOME = "/dashboard";
