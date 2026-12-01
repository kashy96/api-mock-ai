"""Latency and failure injection, for testing how frontends handle slow or broken APIs.

Global settings come from the CLI (``--latency``, ``--error-rate``). Any single
request can also ask for a delay or a status code with headers:

* ``X-Mock-Delay: 1500``  -> wait 1.5 seconds before answering
* ``X-Mock-Status: 503``  -> answer with that error (4xx/5xx) instead of the real response
"""

from __future__ import annotations

import asyncio
import random

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

ERROR_MESSAGES = {
    400: "Bad request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not found",
    408: "Request timeout",
    409: "Conflict",
    422: "Unprocessable entity",
    429: "Too many requests",
    500: "Internal server error",
    502: "Bad gateway",
    503: "Service unavailable",
    504: "Gateway timeout",
}
MAX_DELAY_MS = 60_000


class ChaosMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        latency_ms: tuple[int, int] = (0, 0),
        error_rate: float = 0.0,
        exclude_prefixes: tuple[str, ...] = (),
        seed: int | None = None,
    ) -> None:
        super().__init__(app)
        self.latency_ms = latency_ms
        self.error_rate = error_rate
        self.exclude_prefixes = exclude_prefixes
        self.random = random.Random(seed)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "OPTIONS" or request.url.path.startswith(self.exclude_prefixes):
            return await call_next(request)

        delay = _int_header(request, "x-mock-delay")
        if delay is None and self.latency_ms[1] > 0:
            delay = self.random.randint(*self.latency_ms)
        if delay:
            await asyncio.sleep(min(delay, MAX_DELAY_MS) / 1000)

        status = _int_header(request, "x-mock-status")
        if status is None and self.error_rate and self.random.random() < self.error_rate:
            status = self.random.choice([500, 502, 503])
        if status is not None and 400 <= status <= 599:
            return error_response(status, simulated=True)

        return await call_next(request)


def error_response(status: int, message: str | None = None, **extra: object) -> Response:
    body = {"error": message or ERROR_MESSAGES.get(status, "Error"), "status": status, **extra}
    return JSONResponse(body, status_code=status)


def _int_header(request: Request, name: str) -> int | None:
    value = request.headers.get(name)
    if value is None:
        return None
    try:
        return int(value.strip().removesuffix("ms"))
    except ValueError:
        return None
