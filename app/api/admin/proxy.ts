import { cookies } from "next/headers";

const inferenceUrl = process.env.BICOX_INFERENCE_URL || "http://127.0.0.1:8001";
export const ADMIN_COOKIE = "bicox_admin_session";

export async function getAdminToken() {
  return (await cookies()).get(ADMIN_COOKIE)?.value || "";
}

export async function proxyAdmin(path: string, token: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${inferenceUrl}/v1/admin/${path}`, {
    ...init,
    headers,
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  });
}

export async function backendError(response: Response, fallback: string) {
  const body: unknown = await response.json().catch(() => null);
  if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
    return body.detail;
  }
  return fallback;
}
