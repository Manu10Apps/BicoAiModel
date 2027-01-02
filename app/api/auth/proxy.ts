import { cookies } from "next/headers";

export const AUTH_COOKIE = "bicox_session";
const inferenceUrl = process.env.BICOX_INFERENCE_URL || "http://127.0.0.1:8001";

export async function getSessionToken() {
  return (await cookies()).get(AUTH_COOKIE)?.value || "";
}

export function sameOrigin(request: Request) {
  const origin = request.headers.get("origin");
  const host = request.headers.get("x-forwarded-host")?.split(",")[0].trim()
    || request.headers.get("host");
  const protocol = request.headers.get("x-forwarded-proto")?.split(",")[0].trim()
    || new URL(request.url).protocol.slice(0, -1);
  if (!origin || !host) return false;
  try {
    const originUrl = new URL(origin);
    return originUrl.origin === origin && originUrl.origin === new URL(`${protocol}://${host}`).origin;
  } catch {
    return false;
  }
}

export async function proxyAuth(path: string, init: RequestInit = {}, token = "") {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${inferenceUrl}/v1/${path}`, {
    ...init,
    headers,
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  });
}

export async function responseError(response: Response, fallback: string) {
  const body: unknown = await response.json().catch(() => null);
  if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
    return body.detail;
  }
  return fallback;
}
