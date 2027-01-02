import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { ADMIN_COOKIE, backendError, proxyAdmin } from "../proxy";

export const runtime = "nodejs";

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON request." }, { status: 400 });
  }
  const token = body && typeof body === "object" && "token" in body && typeof body.token === "string"
    ? body.token
    : "";
  if (token.length < 32 || token.length > 4096) {
    return NextResponse.json({ error: "Enter the configured administrator token." }, { status: 400 });
  }

  try {
    const response = await proxyAdmin("status", token);
    if (!response.ok) {
      return NextResponse.json({ error: await backendError(response, "Administrator authentication failed.") }, { status: response.status });
    }
    const cookieStore = await cookies();
    cookieStore.set(ADMIN_COOKIE, token, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "strict",
      path: "/",
      maxAge: 30 * 60,
    });
    return NextResponse.json({ authenticated: true });
  } catch {
    return NextResponse.json({ error: "The internal BicoX administration service is unavailable." }, { status: 503 });
  }
}

export async function DELETE() {
  (await cookies()).delete(ADMIN_COOKIE);
  return new NextResponse(null, { status: 204 });
}
