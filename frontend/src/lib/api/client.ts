/**
 * Server-side client for the ASA Golf API. Pages call it from Server Components, so the browser never talks to the
 * API: the API's local-only guard and its authorization stay in force, and no CORS is needed.
 */
import type { components } from "./schema";

export type Schemas = components["schemas"];
export type Meta = Schemas["Meta"];
export type Envelope<T> = { data: T; meta: Meta };
export type QueryValue = string | number | readonly string[] | null | undefined;
export type Query = Record<string, QueryValue>;

export const DEFAULT_API_URL = "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function apiBaseUrl(): string {
  return process.env.ASA_GOLF_API_URL || DEFAULT_API_URL;
}

export function buildUrl(path: string, query: Query = {}, base: string = apiBaseUrl()): string {
  const url = new URL(`/api/v1${path}`, base);
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined || value === "") continue;
    for (const item of Array.isArray(value) ? value : [value]) url.searchParams.append(key, String(item));
  }
  return url.toString();
}

export async function apiGet<T>(path: string, query?: Query, fetcher: typeof fetch = fetch): Promise<Envelope<T>> {
  let response: Response;
  try {
    response = await fetcher(buildUrl(path, query), { cache: "no-store", headers: { accept: "application/json" } });
  } catch {
    throw new ApiError(503, "api_unreachable", "The ASA Golf API could not be reached.");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(response.status, error?.code ?? "http_error", error?.message ?? `The API answered ${response.status}.`);
  }
  return body as Envelope<T>;
}
