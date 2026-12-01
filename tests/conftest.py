from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api_mock_ai import MockConfig, create_app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PETSTORE = EXAMPLES / "petstore.yaml"
ECOMMERCE = EXAMPLES / "ecommerce.yaml"


@pytest.fixture
def petstore() -> TestClient:
    return TestClient(create_app(PETSTORE, MockConfig(count=5)))


@pytest.fixture
def shop() -> TestClient:
    return TestClient(create_app(ECOMMERCE, MockConfig(count=10, locale="en_PK")))


def minimal_spec(paths: dict, schemas: dict | None = None, **extra) -> dict:
    """Build a small OpenAPI document for focused tests."""
    spec = {"openapi": "3.0.3", "info": {"title": "Test", "version": "1"}, "paths": paths}
    if schemas:
        spec["components"] = {"schemas": schemas}
    spec.update(extra)
    return spec


def json_response(schema: dict, status: str = "200") -> dict:
    return {status: {"description": "ok", "content": {"application/json": {"schema": schema}}}}
