"""Joe's errors. app.py turns each into a JSON answer with its status code."""


class AssistantError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status:
            self.status = status
        self.retry_after = retry_after


class AssistantUnavailable(AssistantError):
    """Joe is switched off, has no key, or Gemini failed (503)."""

    status = 503
    code = "unavailable"


class AssistantBusy(AssistantError):
    """Another Joe request is running for this user (409)."""

    status = 409
    code = "busy"


class AssistantLimited(AssistantError):
    """A usage limit is full (429 + Retry-After)."""

    status = 429
    code = "rate_limited"


class AssistantNotFound(AssistantError):
    status = 404
    code = "not_found"
