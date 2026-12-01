"""Load OpenAPI 3.x documents from files or URLs and resolve local ``$ref``s."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import yaml

from api_mock_ai.errors import SpecError


def load_spec(source: str | Path) -> dict[str, Any]:
    """Load an OpenAPI 3.x document from a local path or an http(s) URL.

    Both YAML and JSON are accepted. Raises :class:`SpecError` if the document
    cannot be read or is not an OpenAPI 3.x document.
    """
    text = _read_source(source)
    try:
        if str(source).lower().endswith(".json") or text.lstrip().startswith("{"):
            spec = json.loads(text)
        else:
            spec = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise SpecError(f"Could not parse {source}: {exc}") from exc

    check_spec(spec)
    return spec


def check_spec(spec: Any) -> None:
    """Raise :class:`SpecError` if ``spec`` is not a usable OpenAPI 3.x document."""
    if not isinstance(spec, dict):
        raise SpecError("The spec must be a YAML/JSON object.")
    if "swagger" in spec:
        raise SpecError(
            "Swagger 2.0 specs are not supported yet. Convert it to OpenAPI 3 first, "
            "e.g. with https://converter.swagger.io"
        )
    version = str(spec.get("openapi", ""))
    if not version.startswith("3."):
        raise SpecError("Missing or unsupported 'openapi' version (expected 3.0 or 3.1).")
    if not isinstance(spec.get("paths"), dict) or not spec["paths"]:
        raise SpecError("The spec has no 'paths', so there is nothing to mock.")


def _read_source(source: str | Path) -> str:
    source_str = str(source)
    if source_str.startswith(("http://", "https://")):
        import httpx

        try:
            response = httpx.get(source_str, follow_redirects=True, timeout=30)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SpecError(f"Could not download {source_str}: {exc}") from exc
        return response.text

    path = Path(source)
    if not path.is_file():
        raise SpecError(f"Spec file not found: {path}")
    return path.read_text(encoding="utf-8")


def resolve_refs(spec: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``spec`` with every local ``$ref`` replaced by its target.

    Circular references are cut off and replaced with a plain object schema, so
    the result is always a finite tree. External references (other files or
    URLs) are not supported and raise :class:`SpecError`.
    """
    return _resolve(spec, spec, frozenset())


def _resolve(node: Any, root: dict[str, Any], seen: frozenset[str]) -> Any:
    if isinstance(node, list):
        return [_resolve(item, root, seen) for item in node]
    if not isinstance(node, dict):
        return node

    ref = node.get("$ref")
    if not isinstance(ref, str):
        return {key: _resolve(value, root, seen) for key, value in node.items()}

    if not ref.startswith("#/"):
        raise SpecError(f"External $ref is not supported yet: {ref}")
    if ref in seen:
        return {"type": "object", "description": f"(circular reference to {ref})"}

    resolved = _resolve(_lookup(root, ref), root, seen | {ref})
    siblings = {key: value for key, value in node.items() if key != "$ref"}
    if siblings and isinstance(resolved, dict):
        # OpenAPI 3.1 allows keywords next to $ref (e.g. a description override).
        resolved = {**resolved, **_resolve(siblings, root, seen)}
    return resolved


def _lookup(root: dict[str, Any], ref: str) -> Any:
    node: Any = root
    for raw_part in ref[2:].split("/"):
        part = unquote(raw_part).replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            raise SpecError(f"Broken $ref: {ref}")
    return node
