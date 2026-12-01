from __future__ import annotations

import json

import pytest
import typer
from typer.testing import CliRunner

from api_mock_ai import __version__
from api_mock_ai.cli import _parse_latency, app
from tests.conftest import ECOMMERCE, PETSTORE

runner = CliRunner()


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0 and __version__ in result.output


def test_validate():
    result = runner.invoke(app, ["validate", str(ECOMMERCE)])
    assert result.exit_code == 0
    assert "ShopSphere Commerce API" in result.output
    assert "/api/users/{userId}/orders" in result.output


def test_validate_bad_spec(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("swagger: '2.0'\n")
    result = runner.invoke(app, ["validate", str(bad)])
    assert result.exit_code == 1


def test_generate_to_stdout():
    result = runner.invoke(app, ["generate", str(PETSTORE), "-n", "3"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert len(data["pets"]) == 3 and len(data["categories"]) == 3


def test_generate_to_file(tmp_path):
    out = tmp_path / "data.json"
    result = runner.invoke(app, ["generate", str(ECOMMERCE), "-n", "2", "-o", str(out)])
    assert result.exit_code == 0
    assert set(json.loads(out.read_text(encoding="utf-8"))) == {
        "users",
        "products",
        "categories",
        "orders",
    }


def test_ai_without_model_fails(monkeypatch):
    monkeypatch.delenv("API_MOCK_AI_MODEL", raising=False)
    result = runner.invoke(app, ["generate", str(PETSTORE), "--ai"])
    assert result.exit_code == 1


@pytest.mark.parametrize(
    ("value", "expected"), [("0", (0, 0)), ("200", (200, 200)), ("100-500ms", (100, 500))]
)
def test_parse_latency(value, expected):
    assert _parse_latency(value) == expected


@pytest.mark.parametrize("value", ["fast", "500-100"])
def test_parse_latency_errors(value):
    with pytest.raises(typer.BadParameter):
        _parse_latency(value)
