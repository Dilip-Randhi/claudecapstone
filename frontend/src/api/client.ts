import type { Problem } from "../types/api";

export const API_URL: string =
  (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000/api/v1";

const TOKEN_KEY = "posrecon.token";
export const SESSION_EXPIRED_EVENT = "posrecon:session-expired";
export const SESSION_EXPIRED_KEY = "posrecon.expired";

export function getToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}
export function setToken(token: string | null): void {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: session lasts for the page only */
  }
}

/** An RFC 9457 problem+json response mapped to an Error. */
export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem;
  constructor(problem: Problem) {
    super(problem.detail ?? problem.title);
    this.name = "ApiError";
    this.status = problem.status;
    this.problem = problem;
  }
}

type Query = Record<string, string | number | undefined | null>;

export function buildQuery(q?: Query): string {
  if (!q) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

export interface RequestOptions {
  method?: "GET" | "POST";
  query?: Query;
  body?: unknown;
}

async function toProblem(res: Response): Promise<Problem> {
  const fallback: Problem = {
    type: "about:blank",
    title: res.statusText || "Request failed",
    status: res.status,
  };
  try {
    const body: unknown = await res.json();
    if (body && typeof body === "object") {
      const b = body as Partial<Problem>;
      return {
        ...fallback,
        ...b,
        title: b.title ?? fallback.title,
        status: typeof b.status === "number" ? b.status : res.status,
      };
    }
  } catch {
    /* non-JSON error body */
  }
  return fallback;
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const init: RequestInit = { method: opts.method ?? "GET", headers };
  if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}${buildQuery(opts.query)}`, init);
  } catch {
    throw new ApiError({
      type: "network",
      title: "Network error",
      status: 0,
      detail: "Cannot reach the API. Check that the backend is running.",
    });
  }
  if (res.status === 401 && token && !path.startsWith("/auth/login")) {
    // The access token expired (or the API was restarted with a new key): end the session cleanly.
    setToken(null);
    try {
      sessionStorage.setItem(SESSION_EXPIRED_KEY, "1");
    } catch {
      /* ignore */
    }
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
  if (!res.ok) throw new ApiError(await toProblem(res));
  return (await res.json()) as T;
}
