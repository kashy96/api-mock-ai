"""Turn a resolved OpenAPI document into routes and REST resources.

A *resource* is a collection that can be listed and addressed by id, e.g.
``/users`` + ``/users/{userId}``. Resources are what make the mock stateful:
``POST /users`` adds a record that ``GET /users/{userId}`` later returns.
Operations that do not fit the collection/item pattern (``/health``,
``/stats``, ``/users/{id}/activate``) are served as *custom* operations whose
responses are generated straight from the response schema.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from api_mock_ai.spec.schema import flatten

HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
ARRAY_WRAPPER_KEYS = ("data", "items", "results", "records", "content", "list", "rows")
PAGINATION_KEYS = {
    "total",
    "count",
    "totalCount",
    "total_count",
    "totalItems",
    "total_items",
    "page",
    "pages",
    "next",
    "previous",
    "cursor",
    "nextCursor",
    "next_cursor",
    "hasMore",
    "has_more",
    "limit",
    "offset",
}

_PARAM_RE = re.compile(r"^\{([^{}]+)\}$")


@dataclass
class Resource:
    """A REST collection such as ``/users`` or ``/users/{userId}/orders``."""

    key: str
    name: str
    schema: dict[str, Any]
    id_field: str = "id"
    id_param: str | None = None
    parent: Resource | None = None
    parent_param: str | None = None

    @property
    def depth(self) -> int:
        return 0 if self.parent is None else self.parent.depth + 1

    @property
    def singular(self) -> str:
        return singularize(self.name)


@dataclass
class Operation:
    """One HTTP method on one path template."""

    method: str
    path: str
    operation_id: str | None = None
    summary: str = ""
    parameters: list[dict[str, Any]] = field(default_factory=list)
    request_schema: dict[str, Any] | None = None
    response_status: int = 200
    response_schema: dict[str, Any] | None = None
    resource: Resource | None = None
    kind: str = "custom"  # list | create | read | update | delete | custom
    description: str = ""
    tags: list[str] = field(default_factory=list)
    responses: list[dict[str, Any]] = field(default_factory=list)  # for the docs page
    request_required: bool = False
    security: list[dict[str, Any]] | None = None  # None = inherit the global setting
    deprecated: bool = False
    index: int = 0  # position in the spec, for documentation order

    def __post_init__(self) -> None:
        self._regex, self._groups = _compile_template(self.path)

    @property
    def param_count(self) -> int:
        return len(self._groups)

    def match(self, path: str) -> dict[str, str] | None:
        found = self._regex.match(path)
        if not found:
            return None
        return {name: found.group(group) for group, name in self._groups.items()}


@dataclass
class ApiModel:
    """Everything the server needs to know about the API being mocked."""

    title: str
    version: str
    base_path: str
    operations: list[Operation]
    resources: dict[str, Resource]
    description: str = ""
    tags: list[dict[str, Any]] = field(default_factory=list)
    security: list[dict[str, Any]] = field(default_factory=list)
    security_schemes: dict[str, Any] = field(default_factory=dict)
    schemas: dict[str, Any] = field(default_factory=dict)

    def match(self, method: str, path: str) -> tuple[Operation, dict[str, str]] | None:
        """Find the operation for ``method`` + ``path``. HEAD falls back to GET."""
        method = method.upper()
        candidates = [method, "GET"] if method == "HEAD" else [method]
        for wanted in candidates:
            for operation in self.operations:
                if operation.method != wanted:
                    continue
                params = operation.match(path)
                if params is not None:
                    return operation, params
        return None

    def allowed_methods(self, path: str) -> list[str]:
        """Methods defined for ``path`` (used to answer 405 vs 404)."""
        return sorted({op.method for op in self.operations if op.match(path) is not None})

    def resources_by_depth(self) -> list[Resource]:
        return sorted(self.resources.values(), key=lambda resource: resource.depth)


def build_model(spec: dict[str, Any], base_path: str | None = None) -> ApiModel:
    """Build an :class:`ApiModel` from a spec whose ``$ref``s are already resolved."""
    info = spec.get("info") or {}
    operations = _collect_operations(spec)
    resources = _detect_resources(operations)

    for operation in operations:
        operation.kind, operation.resource = _classify(operation, resources)

    # Static segments win over parameters: /users/me must match before /users/{id}.
    operations.sort(key=lambda op: (op.param_count, -len(op.path)))

    return ApiModel(
        title=str(info.get("title") or "API"),
        version=str(info.get("version") or "1.0.0"),
        base_path=_normalize_base_path(base_path if base_path is not None else _spec_base(spec)),
        operations=operations,
        resources=resources,
        description=str(info.get("description") or ""),
        tags=[tag for tag in spec.get("tags") or [] if isinstance(tag, dict)],
        security=spec.get("security") or [],
        security_schemes=(spec.get("components") or {}).get("securitySchemes") or {},
        schemas=(spec.get("components") or {}).get("schemas") or {},
    )


# --------------------------------------------------------------------------- operations


def _collect_operations(spec: dict[str, Any]) -> list[Operation]:
    operations: list[Operation] = []
    for path, path_item in (spec.get("paths") or {}).items():
        if not isinstance(path_item, dict):
            continue
        shared_params = path_item.get("parameters") or []
        for method in HTTP_METHODS:
            raw = path_item.get(method)
            if not isinstance(raw, dict):
                continue
            responses = raw.get("responses") or {}
            status, response_schema = _pick_response(responses)
            body = raw.get("requestBody") or {}
            operations.append(
                Operation(
                    method=method.upper(),
                    path=path,
                    operation_id=raw.get("operationId"),
                    summary=raw.get("summary") or path_item.get("summary") or "",
                    parameters=_merge_parameters(shared_params, raw.get("parameters") or []),
                    request_schema=_json_schema(body),
                    response_status=status,
                    response_schema=response_schema,
                    description=raw.get("description") or path_item.get("description") or "",
                    tags=[str(tag) for tag in raw.get("tags") or []] or [_default_tag(path)],
                    responses=[
                        {
                            "status": str(code),
                            "description": (value or {}).get("description", ""),
                            "schema": _json_schema(value or {}),
                        }
                        for code, value in responses.items()
                        if isinstance(value, dict) or value is None
                    ],
                    request_required=bool(body.get("required")),
                    security=raw.get("security"),
                    deprecated=bool(raw.get("deprecated")),
                    index=len(operations),
                )
            )
    return operations


def _default_tag(path: str) -> str:
    """Group untagged operations by their first static path segment."""
    static = [segment for segment in _segments(path) if not _is_param(segment)]
    return static[0].replace("-", " ").replace("_", " ").capitalize() if static else "General"


def _merge_parameters(shared: list[Any], own: list[Any]) -> list[dict[str, Any]]:
    merged = {(p.get("name"), p.get("in")): p for p in shared if isinstance(p, dict)}
    merged.update({(p.get("name"), p.get("in")): p for p in own if isinstance(p, dict)})
    return list(merged.values())


def _pick_response(responses: dict[str, Any]) -> tuple[int, dict[str, Any] | None]:
    """Return the first successful status code and its JSON schema."""
    codes = [str(code) for code in responses]
    success = sorted(code for code in codes if code.startswith("2"))
    chosen = success[0] if success else ("default" if "default" in codes else None)
    if chosen is None:
        return 200, None
    status = int(chosen) if chosen.isdigit() else 200
    response = responses.get(chosen) or responses.get(int(chosen) if chosen.isdigit() else chosen)
    return status, _json_schema(response or {})


def _json_schema(container: dict[str, Any]) -> dict[str, Any] | None:
    """Get the schema of the JSON content of a requestBody or response object."""
    content = container.get("content") or {}
    if not isinstance(content, dict) or not content:
        return None
    media_type = next(
        (mt for mt in content if mt == "application/json"),
        next((mt for mt in content if "json" in mt), next(iter(content))),
    )
    schema = (content.get(media_type) or {}).get("schema")
    return schema if isinstance(schema, dict) else None


# --------------------------------------------------------------------------- resources


def _detect_resources(operations: list[Operation]) -> dict[str, Resource]:
    by_path: dict[str, dict[str, Operation]] = {}
    for operation in operations:
        by_path.setdefault(operation.path, {})[operation.method] = operation

    # A collection key is a path whose last segment is static and which has a
    # list/create operation, or an item path (".../{id}") underneath it.
    keys: dict[str, str | None] = {}  # collection key -> item path
    for path in by_path:
        segments = _segments(path)
        if len(segments) >= 2 and _is_param(segments[-1]) and not _is_param(segments[-2]):
            keys[_join(segments[:-1])] = path
    for path in by_path:
        segments = _segments(path)
        if segments and not _is_param(segments[-1]):
            keys.setdefault(path, None)

    resources: dict[str, Resource] = {}
    for key, item_path in keys.items():
        collection_ops = by_path.get(key, {})
        item_ops = by_path.get(item_path, {}) if item_path else {}
        schema = _item_schema(collection_ops, item_ops)
        if schema is None:
            continue
        schema = flatten(schema)
        id_param = _param_name(_segments(item_path)[-1]) if item_path else None
        resources[key] = Resource(
            key=key,
            name=_segments(key)[-1],
            schema=schema,
            id_field=_id_field(schema, id_param, _segments(key)[-1]),
            id_param=id_param,
        )

    for resource in resources.values():
        segments = _segments(resource.key)
        for index in range(len(segments) - 2, 0, -1):
            if _is_param(segments[index]):
                parent = resources.get(_join(segments[:index]))
                if parent is not None:
                    resource.parent = parent
                    resource.parent_param = _param_name(segments[index])
                break
    return resources


def _item_schema(
    collection_ops: dict[str, Operation], item_ops: dict[str, Operation]
) -> dict[str, Any] | None:
    """Find the schema of one record of a collection, or None if it isn't one."""
    read = item_ops.get("GET")
    if read and _is_object(read.response_schema):
        return unwrap_item_schema(read.response_schema)

    listing = collection_ops.get("GET")
    if listing and listing.response_schema:
        items = array_items(listing.response_schema)
        if _is_object(items):
            return items

    create = collection_ops.get("POST")
    # POST alone (e.g. /auth/login) is an action, not a collection.
    if create and (listing or item_ops):
        for schema in (create.response_schema, create.request_schema):
            if _is_object(schema):
                return unwrap_item_schema(schema)
    return None


def array_items(schema: dict[str, Any] | None) -> dict[str, Any] | None:
    """Item schema of an array response, also for wrappers like ``{"data": [...]}``."""
    if not isinstance(schema, dict):
        return None
    if schema.get("type") == "array" or "items" in schema:
        items = schema.get("items")
        return items if isinstance(items, dict) else {}
    wrapper = array_wrapper_key(schema)
    if wrapper:
        return array_items(schema["properties"][wrapper])
    return None


def array_wrapper_key(schema: dict[str, Any] | None) -> str | None:
    """Name of the array property in a paginated wrapper object, if any."""
    if not isinstance(schema, dict):
        return None
    properties = schema.get("properties") or {}
    arrays = [
        name
        for name, prop in properties.items()
        if isinstance(prop, dict) and (prop.get("type") == "array" or "items" in prop)
    ]
    if not arrays:
        return None
    for preferred in ARRAY_WRAPPER_KEYS:
        if preferred in arrays:
            return preferred
    # Any other single array counts only next to pagination fields, so that
    # e.g. {"total": 3, "users": [...]} is a page but {"topProducts": [...]} is not.
    if len(arrays) == 1 and PAGINATION_KEYS & set(properties):
        return arrays[0]
    return None


def item_wrapper_key(schema: dict[str, Any] | None) -> str | None:
    """Name of the property holding the record in envelopes like ``{"data": {...}}``."""
    if not isinstance(schema, dict):
        return None
    properties = schema.get("properties") or {}
    if "id" in properties:
        return None
    for key in ("data", "item", "result", "record"):
        if _is_object(properties.get(key)):
            return key
    return None


def unwrap_item_schema(schema: dict[str, Any]) -> dict[str, Any]:
    key = item_wrapper_key(schema)
    return schema["properties"][key] if key else schema


def _id_field(schema: dict[str, Any], id_param: str | None, name: str) -> str:
    properties = schema.get("properties") or {}
    singular = singularize(name)
    candidates = ["id"]
    if id_param:
        candidates.append(id_param)
    candidates += [f"{singular}Id", f"{singular}_id", "uuid", "key"]
    for candidate in candidates:
        if candidate in properties:
            return candidate
    for prop in properties:
        if prop.lower().endswith("id"):
            return prop
    return "id"


def _classify(operation: Operation, resources: dict[str, Resource]) -> tuple[str, Resource | None]:
    if operation.path in resources:
        resource = resources[operation.path]
        if operation.method == "GET" and array_items(operation.response_schema) is not None:
            return "list", resource
        if operation.method == "GET" and operation.response_schema is None:
            return "list", resource
        if operation.method == "POST":
            return "create", resource
        return "custom", None

    segments = _segments(operation.path)
    if len(segments) >= 2 and _is_param(segments[-1]):
        resource = resources.get(_join(segments[:-1]))
        if resource is not None and resource.id_param == _param_name(segments[-1]):
            kinds = {"GET": "read", "PUT": "update", "PATCH": "update", "DELETE": "delete"}
            if operation.method in kinds:
                return kinds[operation.method], resource
    return "custom", None


# --------------------------------------------------------------------------- helpers


def singularize(word: str) -> str:
    """Tiny English singularizer, good enough for REST collection names."""
    lower = word.lower()
    if lower.endswith("ies") and len(word) > 3:
        return word[:-3] + "y"
    if lower.endswith(("sses", "shes", "ches", "xes")):
        return word[:-2]
    if lower.endswith("s") and not lower.endswith("ss"):
        return word[:-1]
    return word


def _is_object(schema: Any) -> bool:
    return isinstance(schema, dict) and (
        schema.get("type") == "object" or "properties" in schema or "allOf" in schema
    )


def _segments(path: str) -> list[str]:
    return [segment for segment in path.split("/") if segment]


def _join(segments: list[str]) -> str:
    return "/" + "/".join(segments)


def _is_param(segment: str) -> bool:
    return bool(_PARAM_RE.match(segment))


def _param_name(segment: str) -> str:
    found = _PARAM_RE.match(segment)
    return found.group(1) if found else segment


def _compile_template(path: str) -> tuple[re.Pattern[str], dict[str, str]]:
    groups: dict[str, str] = {}
    parts: list[str] = []
    for segment in _segments(path):
        if _is_param(segment):
            group = f"p{len(groups)}"
            groups[group] = _param_name(segment)
            parts.append(f"(?P<{group}>[^/]+)")
        else:
            parts.append(re.escape(segment))
    return re.compile("^/" + "/".join(parts) + "/?$"), groups


def _spec_base(spec: dict[str, Any]) -> str:
    servers = spec.get("servers") or []
    if not servers or not isinstance(servers[0], dict):
        return ""
    url = str(servers[0].get("url") or "")
    if "{" in url:  # server variables, e.g. https://{region}.api.com/v1
        url = re.sub(r"\{[^}]+\}", "x", url)
    return urlparse(url).path


def _normalize_base_path(path: str) -> str:
    path = "/" + path.strip("/") if path and path.strip("/") else ""
    return path
