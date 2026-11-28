"""Exceptions that are converted into consistent JSON error responses."""


class APIError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message, *, code=None, details=None, status_code=None, headers=None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details
        self.headers = headers or {}


class ValidationError(APIError):
    status_code = 422
    code = "validation_error"

    def __init__(self, details, message="Validation failed. Please check the highlighted fields."):
        super().__init__(message, details=details)


class Unauthorized(APIError):
    status_code = 401
    code = "unauthorized"

    def __init__(self, message="Authentication required.", **kwargs):
        super().__init__(message, **kwargs)


class Forbidden(APIError):
    status_code = 403
    code = "forbidden"

    def __init__(self, message="You do not have permission to perform this action.", **kwargs):
        super().__init__(message, **kwargs)


class NotFound(APIError):
    status_code = 404
    code = "not_found"

    def __init__(self, message="Resource not found.", **kwargs):
        super().__init__(message, **kwargs)


class Conflict(APIError):
    status_code = 409
    code = "conflict"

    def __init__(self, message, **kwargs):
        super().__init__(message, **kwargs)


class TooManyRequests(APIError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, message="Too many requests. Please try again later.", **kwargs):
        super().__init__(message, **kwargs)
