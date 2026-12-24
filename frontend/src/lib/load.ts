import { ApiError } from "./api";

export type LoadError = { status: number; code: string; message: string; retryAfter?: number; requestId?: string };
export type Loaded<T> = { ok: true; data: T } | { ok: false; error: LoadError };

/** Runs a page's API calls; an API failure becomes a value the page renders as an error state. */
export async function attempt<T>(work: () => Promise<T>): Promise<Loaded<T>> {
  try {
    return { ok: true, data: await work() };
  } catch (error) {
    if (error instanceof ApiError) {
      return { ok: false, error: { status: error.status, code: error.code, message: error.message, retryAfter: error.retryAfter,
        requestId: error.requestId } };
    }
    throw error;
  }
}

const SEASON = /^\d{4}-\d{2}$/;

/** The `season` search parameter, if it is a well-formed season label. */
export function seasonParam(value: string | string[] | undefined): string | undefined {
  const season = Array.isArray(value) ? value[0] : value;
  return season && SEASON.test(season) ? season : undefined;
}
