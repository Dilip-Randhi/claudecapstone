import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, SESSION_EXPIRED_EVENT, buildQuery, getToken, request, setToken } from "./client";

function jsonResponse(status: number, body: unknown, ct = "application/json"): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": ct } });
}

describe("api client", () => {
  const fetchMock = vi.fn<typeof fetch>();
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    setToken(null);
  });

  it("sends the Bearer token and Accept header", async () => {
    setToken("abc.def");
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));
    await request("/stores", { query: { date: "2026-12-01" } });
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(String(url)).toBe("http://localhost:8000/api/v1/stores?date=2026-12-01");
    const headers = (init as RequestInit).headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer abc.def");
    expect(headers.Accept).toBe("application/json");
  });

  it("ends the session on a 401 for an authenticated request", async () => {
    setToken("old.token");
    const onExpired = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    fetchMock.mockResolvedValue(jsonResponse(401, { title: "Unauthorized", status: 401 }));
    await expect(request("/stores")).rejects.toBeInstanceOf(ApiError);
    window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
    expect(onExpired).toHaveBeenCalledOnce();
    expect(getToken()).toBeNull();
  });

  it("omits Authorization without a token and serialises JSON bodies", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, {}));
    await request("/auth/login", { method: "POST", body: { username: "u", password: "p" } });
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"username":"u","password":"p"}');
  });

  it("maps problem+json errors to ApiError", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(422, { type: "validation", title: "Validation failed", status: 422, detail: "note too short" }, "application/problem+json"),
    );
    const err = await request("/x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    const e = err as ApiError;
    expect(e.status).toBe(422);
    expect(e.problem.title).toBe("Validation failed");
    expect(e.message).toBe("note too short");
  });

  it("falls back to a generic problem for non-JSON errors and network failures", async () => {
    fetchMock.mockResolvedValueOnce(new Response("boom", { status: 502, statusText: "Bad Gateway" }));
    const e1 = (await request("/x").catch((e: unknown) => e)) as ApiError;
    expect(e1.status).toBe(502);
    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));
    const e2 = (await request("/x").catch((e: unknown) => e)) as ApiError;
    expect(e2.status).toBe(0);
    expect(e2.problem.title).toBe("Network error");
  });

  it("builds queries skipping empty values", () => {
    expect(buildQuery({ a: "1", b: undefined, c: "", d: 0 })).toBe("?a=1&d=0");
    expect(buildQuery()).toBe("");
  });
});
