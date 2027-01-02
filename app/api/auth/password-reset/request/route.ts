import { NextResponse } from "next/server";
import { proxyAuth, responseError, sameOrigin } from "../../proxy";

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
    const response = await proxyAuth("auth/password-reset/request", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) {
      return NextResponse.json({ error: await responseError(response, "Password recovery could not be started.") }, { status: response.status });
    }
    return NextResponse.json(await response.json(), { status: response.status, headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The BicoX account service is unavailable." }, { status: 503 });
  }
}
