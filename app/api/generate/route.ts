import { NextRequest, NextResponse } from "next/server";
import { getSessionToken, sameOrigin } from "../auth/proxy";

export const runtime = "nodejs";
export const maxDuration = 1800;

const inferenceUrl = process.env.BICOX_INFERENCE_URL || "http://127.0.0.1:8001";

export async function POST(request: NextRequest) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Cross-origin requests are not allowed." }, { status: 403 });
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ error: "Sign in to generate music." }, { status: 401 });
  let payload: unknown;
  try {
    payload = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON request." }, { status: 400 });
  }

  try {
    const response = await fetch(`${inferenceUrl}/v1/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(1_800_000),
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "BicoX inference failed." }));
      const message = typeof error.detail === "string" ? error.detail : "BicoX inference failed.";
      return NextResponse.json({ error: message }, { status: response.status });
    }

    return new NextResponse(await response.arrayBuffer(), {
      headers: {
        "Content-Type": response.headers.get("Content-Type") || "audio/wav",
        "Content-Disposition": response.headers.get("Content-Disposition") || 'inline; filename="bicox-generation.wav"',
        "X-BicoX-Metadata": response.headers.get("X-BicoX-Metadata") || "{}",
        "X-BicoX-Credits-Remaining": response.headers.get("X-BicoX-Credits-Remaining") || "0",
        "Cache-Control": "no-store",
      },
    });
  } catch (error) {
    const message = error instanceof Error && error.name === "TimeoutError"
      ? "Music generation timed out. Try a shorter song or check the selected local model service."
      : "Music inference service is unavailable. Start the configured local model service and verify its model files.";
    return NextResponse.json({ error: message }, { status: 503 });
  }
}
