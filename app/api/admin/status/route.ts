import { NextResponse } from "next/server";
import { backendError, getAdminToken, proxyAdmin } from "../proxy";

export const runtime = "nodejs";

export async function GET() {
  const token = await getAdminToken();
  if (!token) return NextResponse.json({ error: "Administrator login required." }, { status: 401 });
  try {
    const response = await proxyAdmin("status", token);
    if (!response.ok) return NextResponse.json({ error: await backendError(response, "Could not load training status.") }, { status: response.status });
    return NextResponse.json(await response.json(), { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The internal BicoX administration service is unavailable." }, { status: 503 });
  }
}
