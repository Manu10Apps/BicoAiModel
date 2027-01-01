import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { AUTH_COOKIE, proxyAuth, responseError, sameOrigin } from "../proxy";

export const runtime = "nodejs";

export async function POST(request: Request) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Cross-origin requests are not allowed." }, { status: 403 });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON request." }, { status: 400 });
  }

  try {
    const response = await proxyAuth("auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) {
      return NextResponse.json({ error: await responseError(response, "Account registration failed.") }, { status: response.status });
    }
    const result: unknown = await response.json();
    if (!result || typeof result !== "object" || !("session_token" in result) || typeof result.session_token !== "string" || !("expires_at" in result) || typeof result.expires_at !== "number" || !("account" in result)) {
      return NextResponse.json({ error: "The account service returned an invalid session." }, { status: 502 });
    }
    const maxAge = Math.min(7 * 24 * 60 * 60, Math.max(0, result.expires_at - Math.floor(Date.now() / 1000)));
    if (maxAge <= 0) return NextResponse.json({ error: "The account session has expired." }, { status: 502 });
    (await cookies()).set(AUTH_COOKIE, result.session_token, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "strict",
      path: "/",
      maxAge,
    });
    return NextResponse.json({ account: result.account }, { status: 201, headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The BicoX account service is unavailable." }, { status: 503 });
  }
}
