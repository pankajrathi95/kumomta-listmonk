/**
 * Browser talks to the API via the same public origin (Caddy).
 * NEXT_PUBLIC_API_URL should be the public base (e.g. http://localhost:18000)
 * or empty string for relative URLs.
 */
const API = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
}

export function getOrgId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("orgId");
}

export async function api<T = any>(
  path: string,
  opts: RequestInit & { auth?: "user" | "none" } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(opts.headers as any),
  };
  if (opts.auth !== "none") {
    const t = getToken();
    if (t) headers.Authorization = `Bearer ${t}`;
  }
  const url = path.startsWith("http") ? path : `${API}${path}`;
  const res = await fetch(url, { ...opts, headers });
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    const msg = data?.detail || data?.message || res.statusText;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data as T;
}

export { API };
