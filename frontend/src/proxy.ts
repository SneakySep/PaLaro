import { NextResponse, type NextRequest } from "next/server";

/**
 * Optimistic gate: bounce requests with no session cookie to /login.
 *
 * This does not validate the session. The backend checks every API request and
 * the client gate handles revoked or expired sessions, so this only saves a
 * round trip for signed-out visitors.
 */
const SESSION_COOKIE = "palaro_session";
const PUBLIC_PATHS = new Set(["/login", "/activate", "/manifest.webmanifest"]);

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (PUBLIC_PATHS.has(pathname)) return NextResponse.next();
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();

  const login = new URL("/login", request.url);
  const next = `${pathname}${search}`;
  if (next && next !== "/") login.searchParams.set("next", next);
  return NextResponse.redirect(login);
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|team-logos|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico|txt|xml)$).*)",
  ],
};
