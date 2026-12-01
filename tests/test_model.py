from __future__ import annotations

from api_mock_ai.spec.loader import load_spec, resolve_refs
from api_mock_ai.spec.model import build_model, singularize
from tests.conftest import ECOMMERCE, PETSTORE, json_response, minimal_spec


def model_for(path):
    return build_model(resolve_refs(load_spec(path)))


def test_detects_resources_and_parents():
    api = model_for(ECOMMERCE)
    assert set(api.resources) == {"/users", "/products", "/categories", "/users/{userId}/orders"}
    orders = api.resources["/users/{userId}/orders"]
    assert orders.parent is api.resources["/users"]
    assert orders.parent_param == "userId"
    assert orders.id_param == "orderId"


def test_allof_schemas_are_flattened():
    users = model_for(ECOMMERCE).resources["/users"]
    assert {"id", "firstName", "email", "createdAt"} <= set(users.schema["properties"])


def test_classifies_operations():
    api = model_for(ECOMMERCE)
    kinds = {(op.method, op.path): op.kind for op in api.operations}
    assert kinds[("GET", "/users")] == "list"
    assert kinds[("POST", "/users")] == "create"
    assert kinds[("GET", "/users/{userId}")] == "read"
    assert kinds[("PUT", "/users/{userId}")] == "update"
    assert kinds[("DELETE", "/users/{userId}")] == "delete"
    assert kinds[("GET", "/users/me")] == "custom"
    assert kinds[("GET", "/stats/dashboard")] == "custom"


def test_static_segments_match_before_parameters():
    api = model_for(ECOMMERCE)
    operation, params = api.match("GET", "/users/me")
    assert operation.path == "/users/me" and params == {}
    operation, params = api.match("GET", "/users/abc")
    assert operation.path == "/users/{userId}" and params == {"userId": "abc"}


def test_head_falls_back_to_get():
    operation, _ = model_for(PETSTORE).match("HEAD", "/pets")
    assert operation.method == "GET"


def test_trailing_slash_matches():
    assert model_for(PETSTORE).match("GET", "/pets/") is not None


def test_base_path_from_servers():
    assert model_for(PETSTORE).base_path == "/v1"
    assert model_for(ECOMMERCE).base_path == "/api"


def test_base_path_override():
    spec = resolve_refs(load_spec(PETSTORE))
    assert build_model(spec, base_path="/").base_path == ""
    assert build_model(spec, base_path="mock/").base_path == "/mock"


def test_object_with_unrelated_array_is_not_a_collection():
    spec = minimal_spec(
        {
            "/stats": {
                "get": {
                    "responses": json_response(
                        {
                            "type": "object",
                            "properties": {
                                "topItems": {
                                    "type": "array",
                                    "items": {"type": "object", "properties": {"x": {}}},
                                }
                            },
                        }
                    )
                }
            }
        }
    )
    assert build_model(resolve_refs(spec)).resources == {}


def test_paginated_wrapper_with_custom_array_name():
    spec = minimal_spec(
        {
            "/users": {
                "get": {
                    "responses": json_response(
                        {
                            "type": "object",
                            "properties": {
                                "total": {"type": "integer"},
                                "users": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {"id": {"type": "integer"}},
                                    },
                                },
                            },
                        }
                    )
                }
            }
        }
    )
    assert "/users" in build_model(resolve_refs(spec)).resources


def test_id_field_from_path_param():
    item = {"type": "object", "properties": {"sku": {"type": "string"}, "name": {}}}
    spec = minimal_spec(
        {
            "/items": {"get": {"responses": json_response({"type": "array", "items": item})}},
            "/items/{sku}": {"get": {"responses": json_response(item)}},
        }
    )
    assert build_model(resolve_refs(spec)).resources["/items"].id_field == "sku"


def test_singularize():
    assert singularize("categories") == "category"
    assert singularize("addresses") == "address"
    assert singularize("users") == "user"
    assert singularize("boxes") == "box"
