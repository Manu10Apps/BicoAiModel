import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { AUTH_COOKIE, getSessionToken, proxyAuth, responseError, sameOrigin } from "../proxy";

export const runtime = "nodejs";

export async function DELETE(request: Request) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Cross-origin requests are not allowed." }, { status: 403 });
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ error: "Sign in to continue." }, { status: 401 });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON request." }, { status: 400 });
  }
  try {
    const response = await proxyAuth("auth/account", {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }, token);
    if (!response.ok) return NextResponse.json({ error: await responseError(response, "Account deletion failed.") }, { status: response.status });
    (await cookies()).delete(AUTH_COOKIE);
    return new NextResponse(null, { status: 204 });
  } catch {
    return NextResponse.json({ error: "The BicoX account service is unavailable." }, { status: 503 });
  }
}
