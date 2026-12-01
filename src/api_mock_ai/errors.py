"""Exceptions raised by api-mock-ai."""


class ApiMockError(Exception):
    """Base class for all api-mock-ai errors."""


class SpecError(ApiMockError):
    """The OpenAPI document could not be loaded or is not supported."""


class GenerationError(ApiMockError):
    """Mock data could not be generated."""
