import { NextResponse } from "next/server";
import { proxyAuth, responseError } from "../proxy";

export const runtime = "nodejs";

export async function GET() {
  try {
    const response = await proxyAuth("auth/config");
    if (!response.ok) {
      return NextResponse.json({ error: await responseError(response, "Could not load account settings.") }, { status: response.status });
    }
    return NextResponse.json(await response.json(), { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The BicoX account service is unavailable." }, { status: 503 });
  }
}
