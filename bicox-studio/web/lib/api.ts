import { z } from "zod";

export type ModelStatus = {
  status: "not_ready" | "ready";
  model_name: string | null;
  message: string;
};

export type GenerationRequest = {
  mode: "full_song" | "instrumental" | "lyrics_only";
  title: string;
  prompt: string;
  lyrics: string | null;
  language: string;
  genre: string;
  mood: string;
  vocal_style: string | null;
  tempo_bpm: number;
  duration_seconds: number;
  instruments: string[];
};

export type GenerationAccepted = {
  job_id: string;
  status: "queued";
};

const ModelStatusSchema = z.object({
  status: z.enum(["not_ready", "ready"]),
  model_name: z.string().nullable(),
  message: z.string(),
});

const GenerationAcceptedSchema = z.object({
  job_id: z.string().uuid(),
  status: z.literal("queued"),
});

const apiBase =
  process.env.NEXT_PUBLIC_BICOX_API_URL?.replace(/\/+$/, "") ??
  "http://localhost:8000";

async function requestJson<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: {
      ...init?.headers,
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
    },
    cache: "no-store",
  });

  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      typeof body === "object" &&
      body !== null &&
      "detail" in body &&
      typeof body.detail === "object" &&
      body.detail !== null &&
      "message" in body.detail &&
      typeof body.detail.message === "string"
        ? body.detail.message
        : `The BicoX API returned HTTP ${response.status}.`;
    throw new Error(detail);
  }
  return schema.parse(body);
}

export function getModelStatus(): Promise<ModelStatus> {
  return requestJson("/api/v1/model/status", ModelStatusSchema);
}

export function submitGeneration(
  payload: GenerationRequest,
): Promise<GenerationAccepted> {
  return requestJson(
    "/api/v1/generations",
    GenerationAcceptedSchema,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function createProceduralPreview(
  payload: GenerationRequest,
): Promise<Blob> {
  const response = await fetch(`${apiBase}/api/v1/previews`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail =
      typeof body === "object" &&
      body !== null &&
      "detail" in body &&
      typeof body.detail === "string"
        ? body.detail
        : `The preview API returned HTTP ${response.status}.`;
    throw new Error(detail);
  }
  if (!response.headers.get("content-type")?.startsWith("audio/wav")) {
    throw new Error("The preview service returned an unsupported audio format.");
  }
  return response.blob();
}
