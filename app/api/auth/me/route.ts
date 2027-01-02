import { NextResponse } from "next/server";
import { getSessionToken, proxyAuth, responseError, sameOrigin } from "../proxy";

export const runtime = "nodejs";

export async function GET() {
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ error: "Sign in to continue." }, { status: 401 });
  try {
    const response = await proxyAuth("auth/me", {}, token);
    if (!response.ok) return NextResponse.json({ error: await responseError(response, "Account session is invalid.") }, { status: response.status });
    return NextResponse.json({ account: await response.json() }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The BicoX account service is unavailable." }, { status: 503 });
  }
}

export async function DELETE(request: Request) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Cross-origin requests are not allowed." }, { status: 403 });
  const token = await getSessionToken();
  if (token) {
    try {
      const response = await proxyAuth("auth/logout", { method: "POST" }, token);
      if (!response.ok && response.status !== 401) {
        const result = NextResponse.json({ error: await responseError(response, "Could not revoke the account session.") }, { status: response.status });
        result.cookies.delete("bicox_session");
        return result;
      }
    } catch {
      const result = NextResponse.json({ error: "The account service is unavailable; the browser session was cleared but server revocation could not be confirmed." }, { status: 503 });
      result.cookies.delete("bicox_session");
      return result;
    }
  }
  const response = new NextResponse(null, { status: 204 });
  response.cookies.delete("bicox_session");
  return response;
}
