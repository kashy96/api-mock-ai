from __future__ import annotations

import json

import pytest

from api_mock_ai.errors import SpecError
from api_mock_ai.spec.loader import load_spec, resolve_refs
from tests.conftest import PETSTORE, minimal_spec


def test_loads_yaml():
    spec = load_spec(PETSTORE)
    assert spec["info"]["title"] == "Pet Store"


def test_loads_json(tmp_path):
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(minimal_spec({"/a": {"get": {"responses": {}}}})))
    assert load_spec(path)["paths"]


def test_missing_file():
    with pytest.raises(SpecError, match="not found"):
        load_spec("does-not-exist.yaml")


def test_rejects_swagger_2(tmp_path):
    path = tmp_path / "old.yaml"
    path.write_text("swagger: '2.0'\npaths: {}\n")
    with pytest.raises(SpecError, match=r"Swagger 2.0"):
        load_spec(path)


def test_rejects_spec_without_paths(tmp_path):
    path = tmp_path / "empty.yaml"
    path.write_text("openapi: 3.0.0\ninfo: {title: x, version: '1'}\npaths: {}\n")
    with pytest.raises(SpecError, match="no 'paths'"):
        load_spec(path)


def test_rejects_invalid_yaml(tmp_path):
    path = tmp_path / "broken.yaml"
    path.write_text("openapi: [unclosed\n")
    with pytest.raises(SpecError, match="Could not parse"):
        load_spec(path)


def test_resolves_refs():
    spec = minimal_spec(
        {},
        {
            "A": {"type": "object", "properties": {"b": {"$ref": "#/components/schemas/B"}}},
            "B": {"type": "string"},
        },
    )
    resolved = resolve_refs(spec)
    assert resolved["components"]["schemas"]["A"]["properties"]["b"] == {"type": "string"}


def test_circular_refs_are_cut():
    spec = minimal_spec(
        {},
        {
            "Node": {
                "type": "object",
                "properties": {"child": {"$ref": "#/components/schemas/Node"}},
            }
        },
    )
    node = resolve_refs(spec)["components"]["schemas"]["Node"]
    child = node["properties"]["child"]
    assert "circular" in child["properties"]["child"]["description"]


def test_ref_siblings_override_target():
    spec = minimal_spec(
        {},
        {
            "A": {"$ref": "#/components/schemas/B", "description": "mine"},
            "B": {"type": "string", "description": "theirs"},
        },
    )
    assert resolve_refs(spec)["components"]["schemas"]["A"]["description"] == "mine"


def test_external_refs_are_rejected():
    spec = minimal_spec({}, {"A": {"$ref": "other.yaml#/B"}})
    with pytest.raises(SpecError, match="External"):
        resolve_refs(spec)


def test_broken_ref():
    spec = minimal_spec({}, {"A": {"$ref": "#/components/schemas/Missing"}})
    with pytest.raises(SpecError, match="Broken"):
        resolve_refs(spec)
