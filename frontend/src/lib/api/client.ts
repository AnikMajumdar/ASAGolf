/**
 * Server-side client for the ASA Golf API. Pages call it from Server Components, so the browser never talks to the
 * API: the API's network guard and its authorization stay in force, and no CORS is needed.
 */
import { cache } from "react";

import { accessToken } from "../auth";
import { ApiError } from "./errors";
import type { components } from "./schema";

export { ApiError };

export type Schemas = components["schemas"];
export type Meta = Schemas["Meta"];
export type Envelope<T> = { data: T; meta: Meta };
export type QueryValue = string | number | readonly string[] | null | undefined;
export type Query = Record<string, QueryValue>;

export const DEFAULT_API_URL = "http://127.0.0.1:8000";
/** How long a page waits for the API before showing "API unavailable" (ASA_GOLF_API_TIMEOUT_MS). A hosted API that
 * was idle can take a few seconds to start. */
export const DEFAULT_TIMEOUT_MS = 15_000;

type TokenSource = () => Promise<string | undefined>;

export function apiBaseUrl(): string {
  return process.env.ASA_GOLF_API_URL || DEFAULT_API_URL;
}

export function apiTimeoutMs(value: string | undefined = process.env.ASA_GOLF_API_TIMEOUT_MS): number {
  const ms = Number(value);
  return Number.isInteger(ms) && ms >= 1_000 && ms <= 60_000 ? ms : DEFAULT_TIMEOUT_MS;
}

export function buildUrl(path: string, query: Query = {}, base: string = apiBaseUrl()): string {
  const url = new URL(`/api/v1${path}`, base);
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined || value === "") continue;
    for (const item of Array.isArray(value) ? value : [value]) url.searchParams.append(key, String(item));
  }
  return url.toString();
}

function retryAfter(response: Response): number | undefined {
  const seconds = Number(response.headers.get("retry-after"));
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : undefined;
}

/** GET a JSON body. The token comes from `accessToken` (lib/auth); it is sent only to the API, from the server. */
export async function apiJson<T>(path: string, query?: Query, fetcher: typeof fetch = fetch,
                                 token: TokenSource = defaultToken): Promise<T> {
  const bearer = await token();
  const headers: Record<string, string> = { accept: "application/json" };
  if (bearer) headers.authorization = `Bearer ${bearer}`;
  let response: Response;
  try {
    response = await fetcher(buildUrl(path, query), { cache: "no-store", headers, signal: AbortSignal.timeout(apiTimeoutMs()) });
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === "TimeoutError";
    throw new ApiError(503, "api_unreachable",
      timedOut ? "The ASA Golf API did not answer in time." : "The ASA Golf API could not be reached.");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string; request_id?: string } } | null)?.error;
    throw new ApiError(response.status, error?.code ?? "http_error", error?.message ?? `The API answered ${response.status}.`,
      retryAfter(response), error?.request_id ?? response.headers.get("x-request-id") ?? undefined);
  }
  return body as T;
}

/** GET a data route, which answers with the envelope. */
export async function apiGet<T>(path: string, query?: Query, fetcher: typeof fetch = fetch,
                                token: TokenSource = defaultToken): Promise<Envelope<T>> {
  return apiJson<Envelope<T>>(path, query, fetcher, token);
}

/** One token per server render: every API call of a page shares it, so Clerk is asked once per page, not per call. */
const defaultToken: TokenSource = cache(() => accessToken());
