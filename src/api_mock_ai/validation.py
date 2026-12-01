"""Validate JSON values against OpenAPI schemas."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator


def to_json_schema(schema: Any, *, for_request: bool = False) -> Any:
    """Convert an OpenAPI 3.0/3.1 schema into plain JSON Schema (draft 2020-12).

    Handles the OpenAPI 3.0 differences that matter for validation:
    ``nullable: true`` and boolean ``exclusiveMinimum``/``exclusiveMaximum``.
    With ``for_request=True``, ``readOnly`` properties are no longer required,
    because clients never send server-generated fields such as ``id``.
    """
    if isinstance(schema, list):
        return [to_json_schema(item, for_request=for_request) for item in schema]
    if not isinstance(schema, dict):
        return schema

    result = {key: to_json_schema(value, for_request=for_request) for key, value in schema.items()}

    if result.pop("nullable", False) and "type" in result:
        types = result["type"] if isinstance(result["type"], list) else [result["type"]]
        result["type"] = [*types, "null"] if "null" not in types else types

    for bound, exclusive in (("minimum", "exclusiveMinimum"), ("maximum", "exclusiveMaximum")):
        flag = result.get(exclusive)
        if not isinstance(flag, bool):
            continue  # already the 3.1 / JSON Schema form: a number
        del result[exclusive]
        if flag and bound in result:
            result[exclusive] = result.pop(bound)

    if for_request and isinstance(result.get("required"), list):
        properties = schema.get("properties") or {}
        result["required"] = [
            name
            for name in result["required"]
            if not (isinstance(properties.get(name), dict) and properties[name].get("readOnly"))
        ]
    return result


def validate(instance: Any, schema: dict[str, Any], *, for_request: bool = False) -> list[str]:
    """Return human-readable validation errors (an empty list means valid)."""
    validator = Draft202012Validator(to_json_schema(schema, for_request=for_request))
    errors = sorted(validator.iter_errors(instance), key=lambda error: list(error.path))
    return [
        f"{'/'.join(str(part) for part in error.path) or '<body>'}: {error.message}"
        for error in errors
    ]


def is_valid(instance: Any, schema: dict[str, Any]) -> bool:
    return not validate(instance, schema)
