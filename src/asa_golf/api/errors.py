"""The API's own errors. Every one becomes `{"error": {"code", "message", "request_id"}}` with its status code."""


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message
        self.headers: dict[str, str] = dict(headers or {})
