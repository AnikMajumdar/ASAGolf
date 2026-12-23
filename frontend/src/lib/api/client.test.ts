import { describe, expect, it, vi } from "vitest";

import { ApiError, apiGet, buildUrl } from "./client";

const response = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

describe("API client", () => {
  it("builds versioned URLs, repeats list parameters and drops empty ones", () => {
    expect(buildUrl("/team/timeline", { season: ["2021-22", "2022-23"], dataset: undefined, order: "desc", limit: 5, q: "" }, "http://127.0.0.1:8765"))
      .toBe("http://127.0.0.1:8765/api/v1/team/timeline?season=2021-22&season=2022-23&order=desc&limit=5");
  });

  it("returns the envelope of a successful response", async () => {
    const fetcher = vi.fn().mockResolvedValue(response(200, { data: [1], meta: { filters: {}, data_version: null, generated_at: "x" } }));
    const result = await apiGet<number[]>("/seasons", undefined, fetcher);
    expect(result.data).toEqual([1]);
    expect(fetcher.mock.calls[0][1]).toMatchObject({ cache: "no-store" });
  });

  it("turns the API's error body into an ApiError with its code", async () => {
    const fetcher = vi.fn().mockResolvedValue(response(404, { error: { code: "player_not_found", message: "no UC Davis roster player with id 9" } }));
    await expect(apiGet("/players/9/summary", undefined, fetcher)).rejects.toMatchObject({
      name: "ApiError", status: 404, code: "player_not_found", message: "no UC Davis roster player with id 9" });
  });

  it("reports an unreachable API without leaking the network error", async () => {
    const fetcher = vi.fn().mockRejectedValue(new TypeError("connect ECONNREFUSED 127.0.0.1:8765"));
    const error = await apiGet("/seasons", undefined, fetcher).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 503, code: "api_unreachable" });
    expect(String((error as Error).message)).not.toContain("ECONNREFUSED");
  });

  it("copes with a non-JSON error page", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response("<html>bad gateway</html>", { status: 502 }));
    await expect(apiGet("/seasons", undefined, fetcher)).rejects.toMatchObject({ status: 502, code: "http_error" });
  });

  it("sends the access token only when there is one", async () => {
    const ok = () => response(200, { data: [], meta: { filters: {}, data_version: null, generated_at: "x" } });
    const fetcher = vi.fn().mockImplementation(async () => ok());
    await apiGet("/seasons", undefined, fetcher, async () => "token-123");
    await apiGet("/seasons", undefined, fetcher, async () => undefined);
    expect(fetcher.mock.calls[0][1].headers).toMatchObject({ authorization: "Bearer token-123" });
    expect(fetcher.mock.calls[1][1].headers).not.toHaveProperty("authorization");
  });

  it("keeps the wait from a rate-limited answer", async () => {
    const limited = new Response(JSON.stringify({ error: { code: "rate_limited", message: "too many requests; retry after 20 s" } }),
      { status: 429, headers: { "content-type": "application/json", "retry-after": "20" } });
    await expect(apiGet("/seasons", undefined, vi.fn().mockResolvedValue(limited), async () => undefined))
      .rejects.toMatchObject({ status: 429, code: "rate_limited", retryAfter: 20 });
  });
});

