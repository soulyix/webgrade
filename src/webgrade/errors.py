"""Exception hierarchy and the single mapping from exceptions to user-facing errors.

Every layer raises subclasses of ``WebGradeError``. Frontends (CLI, future REST/GUI) call
``to_error_info`` instead of inspecting exception types themselves.
"""

from enum import IntEnum
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError


class ExitCode(IntEnum):
    OK = 0
    ERROR = 1
    USAGE = 2
    INTERRUPTED = 130


class WebGradeError(Exception):
    """Base class for all expected, user-reportable errors."""

    code: ClassVar[str] = "webgrade_error"
    exit_code: ClassVar[ExitCode] = ExitCode.ERROR


class InvalidUrlError(WebGradeError):
    code = "invalid_url"
    exit_code = ExitCode.USAGE


class FetchError(WebGradeError):
    code = "fetch_error"


class FetchTimeoutError(FetchError):
    code = "timeout"


class TlsError(FetchError):
    code = "tls_error"


class NetworkError(FetchError):
    code = "network_error"


class TooManyRedirectsError(FetchError):
    code = "too_many_redirects"


class UnsafeRedirectError(FetchError):
    code = "unsafe_redirect"


class ResponseTooLargeError(FetchError):
    code = "response_too_large"


class UnsupportedContentError(FetchError):
    code = "unsupported_content"


class RequestBudgetExceededError(FetchError):
    code = "request_budget_exceeded"


class AnalysisTimeoutError(WebGradeError):
    code = "deadline_exceeded"


class RegistryError(WebGradeError):
    code = "registry_error"


class ReportError(WebGradeError):
    code = "report_error"


class ErrorInfo(BaseModel):
    """Serializable description of a failure, safe to show to a user or return from an API."""

    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    exit_code: int


def to_error_info(exc: BaseException) -> ErrorInfo:
    """Map any exception to ``ErrorInfo``. The only place that does this."""
    if isinstance(exc, WebGradeError):
        return ErrorInfo(code=exc.code, message=str(exc), exit_code=int(exc.exit_code))
    if isinstance(exc, ValidationError):
        details = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return ErrorInfo(code="invalid_config", message=details, exit_code=int(ExitCode.USAGE))
    # Never surface the exception text: it may contain URLs, page data, or system info.
    message = f"Unexpected error: {type(exc).__name__}"
    return ErrorInfo(code="internal_error", message=message, exit_code=int(ExitCode.ERROR))
