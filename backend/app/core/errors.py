class OmniMindError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotConfiguredError(OmniMindError):
    status_code = 503
    code = "not_configured"


class ProviderError(OmniMindError):
    status_code = 502
    code = "provider_error"


class ProviderUnavailable(ProviderError):
    code = "provider_unavailable"


class RateLimited(ProviderError):
    status_code = 429
    code = "rate_limited"


class PrivacyViolation(OmniMindError):
    status_code = 403
    code = "privacy_restriction"


class AuthError(OmniMindError):
    status_code = 401
    code = "auth_error"


class Forbidden(OmniMindError):
    status_code = 403
    code = "forbidden"


class NotFound(OmniMindError):
    status_code = 404
    code = "not_found"


class ValidationFailed(OmniMindError):
    status_code = 422
    code = "validation_error"


class ConfirmationRequired(OmniMindError):
    status_code = 409
    code = "confirmation_required"


class EmbeddingDimensionError(OmniMindError):
    status_code = 500
    code = "embedding_dimension_mismatch"
