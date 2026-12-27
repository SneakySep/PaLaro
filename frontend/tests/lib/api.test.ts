import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "@/lib/api";

function fakeResponse(
  status: number,
  body: unknown,
  { jsonThrows = false }: { jsonThrows?: boolean } = {}
): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => {
      if (jsonThrows) throw new SyntaxError("not json");
      return body;
    },
  } as Response;
}

function clearCookie() {
  document.cookie = "palaro_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
}

describe("apiFetch", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    clearCookie();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    clearCookie();
  });

  it("sends cookie credentials and attaches the CSRF cookie to mutations", async () => {
    document.cookie = "palaro_csrf=tok%2B123; path=/";
    fetchMock.mockResolvedValue(fakeResponse(200, { ok: true }));

    await apiFetch("/api/v1/auth/logout", { method: "post" });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/api\/v1\/auth\/logout$/);
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    const headers = init.headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBe("tok+123");
  });

  it("does not attach CSRF headers to reads or override an explicit token", async () => {
    document.cookie = "palaro_csrf=cookie-token; path=/";
    fetchMock.mockResolvedValue(fakeResponse(200, {}));

    await apiFetch("/api/v1/games");
    const getHeaders = (fetchMock.mock.calls[0] as [string, RequestInit])[1]
      .headers as Headers;
    expect(getHeaders.has("X-CSRF-Token")).toBe(false);

    await apiFetch("/api/v1/auth/login", {
      method: "POST",
      headers: { "X-CSRF-Token": "explicit" },
    });
    const postHeaders = (fetchMock.mock.calls[1] as [string, RequestInit])[1]
      .headers as Headers;
    expect(postHeaders.get("X-CSRF-Token")).toBe("explicit");
  });

  it("parses structured API errors into ApiError", async () => {
    fetchMock.mockResolvedValue(
      fakeResponse(400, {
        detail: { code: "invalid_refund", message: "Refund is too large." },
      })
    );

    await expect(
      apiFetch("/api/v1/admin/payments/1/refund", { method: "POST" })
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 400,
      code: "invalid_refund",
      message: "Refund is too large.",
    });

    fetchMock.mockResolvedValue(fakeResponse(500, { detail: "Server down" }));
    await expect(apiFetch("/api/v1/x")).rejects.toMatchObject({
      status: 500,
      message: "Server down",
      code: null,
    });

    fetchMock.mockResolvedValue(
      fakeResponse(418, null, { jsonThrows: true })
    );
    await expect(apiFetch("/api/v1/x")).rejects.toMatchObject({
      status: 418,
      message: "Request failed (418)",
    });
  });

  it("broadcasts unauthorized responses unless the call opts out", async () => {
    const listener = vi.fn();
    window.addEventListener("palaro:unauthorized", listener);
    fetchMock.mockResolvedValue(fakeResponse(401, {}));

    await expect(apiFetch("/api/v1/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledTimes(1);

    await expect(
      apiFetch("/api/v1/auth/me", {}, { notifyUnauthorized: false })
    ).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledTimes(1);

    fetchMock.mockResolvedValue(fakeResponse(403, {}));
    await expect(apiFetch("/api/v1/admin")).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener("palaro:unauthorized", listener);
  });

  it("turns network failures into a status-0 ApiError", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(apiFetch("/api/v1/games")).rejects.toMatchObject({
      status: 0,
      message: "The API is unreachable. Check your connection.",
    });
  });
});
