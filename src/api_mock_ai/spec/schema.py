"""Helpers for working with (already ``$ref``-resolved) schemas."""

from __future__ import annotations

from typing import Any


def flatten(schema: dict[str, Any]) -> dict[str, Any]:
    """Merge ``allOf`` parts and pick the first non-null ``oneOf``/``anyOf`` option.

    The result is a single schema whose ``properties`` and ``required`` lists
    can be read directly, which is all the generators and the store need.
    """
    if "allOf" in schema:
        merged: dict[str, Any] = {k: v for k, v in schema.items() if k != "allOf"}
        properties: dict[str, Any] = dict(merged.get("properties") or {})
        required: list[str] = list(merged.get("required") or [])
        for part in schema["allOf"]:
            if not isinstance(part, dict):
                continue
            part = flatten(part)
            properties.update(part.get("properties") or {})
            required += [name for name in part.get("required") or [] if name not in required]
            for key, value in part.items():
                if key not in {"properties", "required"}:
                    merged.setdefault(key, value)
        if properties:
            merged["properties"] = properties
            merged.setdefault("type", "object")
        if required:
            merged["required"] = required
        schema = merged
    for key in ("oneOf", "anyOf"):
        options = schema.get(key)
        if isinstance(options, list) and options:
            chosen = next(
                (o for o in options if isinstance(o, dict) and o.get("type") != "null"),
                options[0],
            )
            rest = {k: v for k, v in schema.items() if k != key}
            return flatten({**rest, **chosen})
    return schema
