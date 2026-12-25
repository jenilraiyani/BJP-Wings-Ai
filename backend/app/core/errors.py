class AppError(Exception):
    """Expected failure that is safe to show to the user."""

    def __init__(self, message: str, status: int = 400, code: str = "bad_request", details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details = details


class NotFound(AppError):
    def __init__(self, what: str):
        super().__init__(f"{what} was not found in this project.", 404, "not_found")


class ProviderError(AppError):
    def __init__(self, message: str):
        super().__init__(message, 502, "model_error")
