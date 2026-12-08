"""api-mock-ai: realistic, stateful mock APIs from any OpenAPI spec."""

__version__ = "0.1.1"

from api_mock_ai.config import MockConfig

__all__ = ["MockConfig", "__version__", "create_app"]


def __getattr__(name: str):
    # Imported on first use, so the CLI starts without loading FastAPI.
    if name == "create_app":
        from api_mock_ai.server import create_app

        return create_app
    raise AttributeError(f"module 'api_mock_ai' has no attribute {name!r}")
