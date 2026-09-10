"""Safe errors: remote response bodies, bearer tokens and CLI stderr are never interpolated."""


class DeploymentError(Exception):
    """A user-actionable, sanitized failure."""

    exit_code = 1


class ValidationError(DeploymentError):
    exit_code = 2


class AuthenticationError(DeploymentError):
    exit_code = 3


class ApiError(DeploymentError):
    exit_code = 4


class OutcomeUnknown(DeploymentError):
    """A write might have been accepted. Do not blindly repeat it."""

    exit_code = 5


class VerificationError(DeploymentError):
    exit_code = 6


class ConflictError(DeploymentError):
    exit_code = 7
