import { NextResponse } from "next/server";
import { backendError, getAdminToken, proxyAdmin } from "../proxy";

export const runtime = "nodejs";

export async function GET() {
  const token = await getAdminToken();
  if (!token) return NextResponse.json({ error: "Administrator login required." }, { status: 401 });
  try {
    const response = await proxyAdmin("feedback", token);
    if (!response.ok) return NextResponse.json({ error: await backendError(response, "Could not load feedback.") }, { status: response.status });
    return NextResponse.json(await response.json(), { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The internal BicoX administration service is unavailable." }, { status: 503 });
  }
}

export async function POST(request: Request) {
  const token = await getAdminToken();
  if (!token) return NextResponse.json({ error: "Administrator login required." }, { status: 401 });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON request." }, { status: 400 });
  }
  try {
    const response = await proxyAdmin("feedback", token, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) return NextResponse.json({ error: await backendError(response, "Could not submit feedback.") }, { status: response.status });
    return NextResponse.json(await response.json(), { status: 201 });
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
  if (!body || typeof body !== "object" || !("id" in body) || typeof body.id !== "number" || !Number.isInteger(body.id) || body.id < 1) {
    return NextResponse.json({ error: "A valid feedback record ID is required." }, { status: 400 });
  }
  try {
    const { id, ...review } = body;
    const response = await proxyAdmin(`feedback/${id}`, token, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(review),
    });
    if (!response.ok) return NextResponse.json({ error: await backendError(response, "Could not resolve feedback.") }, { status: response.status });
    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json({ error: "The internal BicoX administration service is unavailable." }, { status: 503 });
  }
}
