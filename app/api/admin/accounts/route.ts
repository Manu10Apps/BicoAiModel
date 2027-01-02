import { NextResponse } from "next/server";
import { backendError, getAdminToken, proxyAdmin } from "../proxy";

export const runtime = "nodejs";

export async function GET() {
  const token = await getAdminToken();
  if (!token) return NextResponse.json({ error: "Administrator login required." }, { status: 401 });
  try {
    const response = await proxyAdmin("accounts", token);
    if (!response.ok) return NextResponse.json({ error: await backendError(response, "Could not load accounts.") }, { status: response.status });
    return NextResponse.json(await response.json(), { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The internal BicoX administration service is unavailable." }, { status: 503 });
  }
}

export async function PATCH(request: Request) {
  const token = await getAdminToken();
  if (!token) return NextResponse.json({ error: "Administrator login required." }, { status: 401 });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON request." }, { status: 400 });
  }
  if (!body || typeof body !== "object" || !("account_id" in body) || typeof body.account_id !== "string" || !body.account_id
    || !("plan" in body) || typeof body.plan !== "string" || !["free", "pro", "premium", "platinum"].includes(body.plan)) {
    return NextResponse.json({ error: "A valid account ID and subscription plan are required." }, { status: 400 });
  }
  try {
    const response = await proxyAdmin(`accounts/${encodeURIComponent(body.account_id)}/plan`, token, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan: body.plan }),
    });
    if (!response.ok) return NextResponse.json({ error: await backendError(response, "Could not assign the subscription plan.") }, { status: response.status });
    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json({ error: "The internal BicoX administration service is unavailable." }, { status: 503 });
  }
}
