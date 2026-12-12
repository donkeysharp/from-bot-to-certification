"""Turns AWS failures into messages that are safe to show on a projector.

Raw AWS messages can contain account IDs and ARNs, so they go to the server
log only.
"""

import logging

from botocore import exceptions as boto_exc

logger = logging.getLogger("uvicorn.error")

CREDENTIAL_CODES = {
    "ExpiredToken",
    "ExpiredTokenException",
    "InvalidClientTokenId",
    "InvalidSignatureException",
    "UnrecognizedClientException",
}
THROTTLE_CODES = {
    "ServiceQuotaExceededException",
    "ThrottlingException",
    "TooManyRequestsException",
}
CREDENTIAL_EXCEPTIONS = (
    boto_exc.CredentialRetrievalError,
    boto_exc.NoCredentialsError,
    boto_exc.PartialCredentialsError,
    boto_exc.ProfileNotFound,
    boto_exc.SSOError,
    boto_exc.TokenRetrievalError,
)
NETWORK_EXCEPTIONS = (
    boto_exc.ConnectionError,
    boto_exc.HTTPClientError,
)


class AppError(Exception):
    def __init__(self, code: str, status: int, message: str, hint: str):
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message
        self.hint = hint

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "hint": self.hint}


def config_missing(names: list[str]) -> AppError:
    return AppError(
        "config_missing",
        503,
        "Missing configuration: " + ", ".join(names),
        "Set the missing values in .env and restart the app.",
    )


def credentials_error() -> AppError:
    return AppError(
        "credentials",
        503,
        "AWS credentials are missing, invalid or expired.",
        "Check AWS_PROFILE in .env, or sign in to AWS again.",
    )


def access_denied(operation: str) -> AppError:
    return AppError(
        "access_denied",
        503,
        f"AWS denied access to {operation}.",
        "Check the app IAM policy and that the model is enabled in this account.",
    )


def kb_not_found() -> AppError:
    return AppError(
        "kb_not_found",
        503,
        "Knowledge Base not found.",
        "Check KNOWLEDGE_BASE_ID and AWS_REGION in .env.",
    )


def guardrail_not_found() -> AppError:
    return AppError(
        "guardrail_not_found",
        503,
        "The guardrail was not found or is not valid for this model.",
        "Check GUARDRAIL_ID and GUARDRAIL_VERSION in .env.",
    )


def model_unavailable() -> AppError:
    return AppError(
        "model_unavailable",
        503,
        "The configured model is not available.",
        "Check BEDROCK_MODEL_ID in .env, or switch to the backup model.",
    )


def throttled() -> AppError:
    return AppError(
        "throttled", 429, "AWS is throttling requests.", "Wait a moment and try again."
    )


def timeout() -> AppError:
    return AppError(
        "timeout",
        504,
        "AWS did not respond in time.",
        "Check the network connection and try again.",
    )


def aws_error(detail: str) -> AppError:
    return AppError(
        "aws_error",
        502,
        f"AWS returned an unexpected error ({detail}).",
        "See the server log for details.",
    )


def from_aws(exc: Exception, operation: str) -> AppError:
    """Map a boto3 exception raised by `operation` to an AppError."""
    logger.warning("AWS call %s failed: %s: %s", operation, type(exc).__name__, exc)

    if isinstance(exc, CREDENTIAL_EXCEPTIONS):
        return credentials_error()
    if isinstance(exc, NETWORK_EXCEPTIONS):
        return timeout()
    if not isinstance(exc, boto_exc.ClientError):
        return aws_error(type(exc).__name__)

    error = exc.response.get("Error", {})
    code = error.get("Code", "Unknown")
    text = error.get("Message", "").lower()

    if code in CREDENTIAL_CODES:
        return credentials_error()
    if code in THROTTLE_CODES:
        return throttled()
    if code == "ModelTimeoutException":
        return timeout()
    if code == "AccessDeniedException":
        return access_denied(operation)
    if code in {"ResourceNotFoundException", "ValidationException"}:
        if operation == "retrieve":
            if code == "ResourceNotFoundException" or "knowledgebaseid" in text:
                return kb_not_found()
        elif "guardrail" in text:
            return guardrail_not_found()
        elif code == "ResourceNotFoundException" or "model" in text:
            return model_unavailable()
    return aws_error(code)
