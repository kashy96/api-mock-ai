"""api-mock-ai: realistic, stateful mock APIs from any OpenAPI spec."""

__version__ = "0.1.0"

from api_mock_ai.config import MockConfig
from api_mock_ai.server import create_app

__all__ = ["MockConfig", "__version__", "create_app"]
