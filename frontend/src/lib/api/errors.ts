/** An API failure, in the API's own terms (status, error code, message). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    /** Seconds to wait before retrying (429 rate_limited, 503 database_busy). */
    readonly retryAfter?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
