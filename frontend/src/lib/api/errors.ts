/** An API failure, in the API's own terms (status, error code, message). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    /** Seconds to wait before retrying (429 rate_limited, 503 database_busy). */
    readonly retryAfter?: number,
    /** The API's X-Request-ID for this failure, to find it in the API's logs. */
    readonly requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
