import { NextResponse } from "next/server";

export const runtime = "nodejs";

const inferenceUrl = process.env.BICOX_INFERENCE_URL || "http://127.0.0.1:8001";

export async function GET() {
  try {
    const response = await fetch(`${inferenceUrl}/v1/models`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) throw new Error(`Inference service returned ${response.status}`);
    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json({
      device: "unavailable",
      models: [
        { id: "bicox-v2.6", name: "BicoX v2.6", available: false, loaded: false, reason: "Inference service is not running." },
        { id: "bicox-v4.0", name: "BicoX v4.0", available: false, loaded: false, reason: "Inference service is not running." },
        { id: "bicox-v4.1", name: "BicoX v4.1", available: false, loaded: false, reason: "Inference service is not running." },
      ],
    });
  }
}
