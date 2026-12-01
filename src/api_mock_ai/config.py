"""Runtime configuration shared by the CLI, the server and the generators."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class MockConfig:
    """Options that control how the mock server generates and serves data.

    Attributes:
        count: Number of records generated per resource (e.g. 10 users, 10 orders).
        seed: Random seed. The same seed always produces the same data.
        locale: Faker locale used for names, addresses, phone numbers, etc.
        use_ai: Generate seed data with an LLM instead of Faker.
        model: LiteLLM model string, e.g. ``"ollama/llama3.1"``. Required when ``use_ai``.
        latency_ms: (min, max) artificial latency added to every API response.
        error_rate: Probability (0..1) that a request fails with a simulated 5xx error.
        cors: Allow cross-origin requests (needed by frontends on another port).
        validate_requests: Reject request bodies that do not match the spec with HTTP 422.
        cache_dir: Where AI-generated seed data is cached between runs.
        refresh: Ignore the cache and regenerate AI data.
        base_path: Prefix for all routes. ``None`` derives it from the spec's ``servers``.
    """

    count: int = 10
    seed: int = 42
    locale: str = "en_US"
    use_ai: bool = False
    model: str | None = None
    latency_ms: tuple[int, int] = (0, 0)
    error_rate: float = 0.0
    cors: bool = True
    validate_requests: bool = True
    cache_dir: Path = field(default_factory=lambda: Path(".api-mock-ai"))
    refresh: bool = False
    base_path: str | None = None

    def __post_init__(self) -> None:
        if self.count < 0:
            raise ValueError("count must be >= 0")
        if not 0.0 <= self.error_rate <= 1.0:
            raise ValueError("error_rate must be between 0 and 1")
        low, high = self.latency_ms
        if low < 0 or high < low:
            raise ValueError("latency_ms must be (min, max) with 0 <= min <= max")
        if self.use_ai and not self.model:
            raise ValueError(
                "An LLM model is required for AI generation, e.g. model='ollama/llama3.1'"
            )
