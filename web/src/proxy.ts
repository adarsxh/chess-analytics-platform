import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "chess_session"; // proxy runs apart from the app: no shared imports
const PUBLIC_PATHS = ["/sign-in", "/session-expired", "/forgot-password", "/reset-password"];

/**
 * A quick check before any page renders: no session cookie, no app (sign in first); signed
 * in, no sign-in page. Only a hint: the API decides whether the session is valid.
 */
export function proxy(request: NextRequest) {
  const signedIn = request.cookies.has(SESSION_COOKIE);
  const path = request.nextUrl.pathname;
  const isPublic = PUBLIC_PATHS.some((p) => path === p || path.startsWith(`${p}/`));
  if (!signedIn && !isPublic) {
    return NextResponse.redirect(new URL("/sign-in", request.url));
  }
  if (signedIn && path === "/sign-in") {
    return NextResponse.redirect(new URL("/", request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|engine/|favicon.ico|.*\\.(?:svg|png|ico)$).*)"],
};
