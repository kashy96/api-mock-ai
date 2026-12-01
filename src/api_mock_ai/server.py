"""The FastAPI application that serves the mock API."""

from __future__ import annotations

import copy
import html
import json
import math
import zlib
from importlib import resources as package_files
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import HTMLResponse, JSONResponse, Response

from api_mock_ai import __version__
from api_mock_ai.chaos import ChaosMiddleware, error_response
from api_mock_ai.config import MockConfig
from api_mock_ai.docs import build_docs_payload
from api_mock_ai.generate import SeedData, link_parent, load_or_build_seed
from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.spec.loader import check_spec, load_spec, resolve_refs
from api_mock_ai.spec.model import (
    ApiModel,
    Operation,
    Resource,
    array_items,
    array_wrapper_key,
    build_model,
    item_wrapper_key,
)
from api_mock_ai.spec.schema import flatten
from api_mock_ai.store import Store
from api_mock_ai.validation import validate

MOCK_PREFIX = "/__mock__"
ALL_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]

LIMIT_PARAMS = ("limit", "per_page", "perPage", "page_size", "pageSize", "size", "take")
OFFSET_PARAMS = ("offset", "skip")
SORT_PARAMS = ("sort", "sort_by", "sortBy", "order_by", "orderBy")
SEARCH_PARAMS = ("q", "search", "query")
RESERVED_PARAMS = {*LIMIT_PARAMS, *OFFSET_PARAMS, *SORT_PARAMS, *SEARCH_PARAMS, "page", "order"}
DEFAULT_PAGE_SIZE = 20


def create_app(
    spec: str | Path | dict[str, Any],
    config: MockConfig | None = None,
    *,
    seed_data: SeedData | None = None,
) -> FastAPI:
    """Create the mock server for an OpenAPI spec.

    Args:
        spec: Path or URL of an OpenAPI 3.x document, or the parsed document.
        config: Generation and behaviour options. Defaults to :class:`MockConfig`.
        seed_data: Pre-generated data (e.g. from ``api-mock-ai generate``).

    Example::

        from api_mock_ai import create_app
        app = create_app("openapi.yaml")   # run with: uvicorn module:app
    """
    config = config or MockConfig()
    if isinstance(spec, dict):
        check_spec(spec)
        raw = spec
    else:
        raw = load_spec(spec)
    resolved = resolve_refs(raw)
    api = build_model(resolved, base_path=config.base_path)
    if seed_data is None:
        seed_data = load_or_build_seed(api, resolved, config)
    store = Store(api, seed_data, FakerGenerator(config.locale, config.seed + 1))
    responder = Responder(api, store, FakerGenerator(config.locale, config.seed + 2), config)

    reserved = {"/docs", "/openapi.json"}
    taken = {api.base_path + op.path for op in api.operations}
    docs_url, openapi_url = (
        ("/docs", "/openapi.json")
        if not reserved & taken
        else (f"{MOCK_PREFIX}/docs", f"{MOCK_PREFIX}/openapi.json")
    )

    app = FastAPI(
        title=f"{api.title} (mock)",
        version=api.version,
        docs_url=None,  # replaced by the built-in documentation page below
        openapi_url=openapi_url,
        redoc_url=None,
    )
    app.state.api = api
    app.state.store = store
    app.state.config = config
    app.state.docs_url = docs_url

    # /openapi.json serves the real API, pointed at the mock, for clients and tools.
    public_spec = copy.deepcopy(raw)
    public_spec["servers"] = [{"url": api.base_path or "/", "description": "api-mock-ai"}]
    app.openapi = lambda: public_spec  # type: ignore[method-assign]

    @app.get(f"{MOCK_PREFIX}/health", include_in_schema=False)
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "api": api.title}

    @app.get(f"{MOCK_PREFIX}/resources", include_in_schema=False)
    def resources() -> list[dict[str, Any]]:
        snapshot = store.snapshot()
        return [
            {
                "name": resource.name,
                "path": api.base_path + resource.key,
                "idField": resource.id_field,
                "parent": resource.parent.name if resource.parent else None,
                "count": len(snapshot.get(resource.key, [])),
            }
            for resource in api.resources_by_depth()
        ]

    docs_page = (
        package_files.files("api_mock_ai")
        .joinpath("static/docs.html")
        .read_text(encoding="utf-8")
        .replace("__TITLE__", html.escape(api.title))
        .replace("__ROUTES_URL__", f"{MOCK_PREFIX}/routes")
    )

    @app.get(docs_url, include_in_schema=False)
    def docs() -> HTMLResponse:
        return HTMLResponse(docs_page)

    @app.get(f"{MOCK_PREFIX}/routes", include_in_schema=False)
    def routes() -> dict[str, Any]:
        return build_docs_payload(responder, openapi_url)

    @app.get(f"{MOCK_PREFIX}/data", include_in_schema=False)
    def data() -> dict[str, Any]:
        return store.snapshot()

    @app.post(f"{MOCK_PREFIX}/reset", include_in_schema=False)
    def reset() -> dict[str, Any]:
        store.reset()
        return {"reset": True}

    @app.api_route("/{full_path:path}", methods=ALL_METHODS, include_in_schema=False)
    async def mock(request: Request, full_path: str) -> Response:
        return await responder.handle(request, docs_url)

    app.add_middleware(
        ChaosMiddleware,
        latency_ms=config.latency_ms,
        error_rate=config.error_rate,
        exclude_prefixes=(MOCK_PREFIX, docs_url, openapi_url),
        seed=config.seed,
    )
    if config.cors:  # added last = outermost, so even simulated errors get CORS headers
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["*"],
        )
    return app


class Responder:
    """Turns a matched request into a response using the store and generators."""

    def __init__(
        self, api: ApiModel, store: Store, faker: FakerGenerator, config: MockConfig
    ) -> None:
        self.api = api
        self.store = store
        self.faker = faker
        self.config = config

    async def handle(self, request: Request, docs_url: str) -> Response:
        method = request.method.upper()
        path = request.url.path
        base = self.api.base_path
        if base:
            if path != base and not path.startswith(base + "/"):
                return self._not_found(method, request.url.path, docs_url)
            path = path[len(base) :] or "/"

        found = self.api.match(method, path)
        if found is None:
            allowed = self.api.allowed_methods(path)
            if allowed:
                response = error_response(405, f"{method} is not allowed here", allowed=allowed)
                response.headers["Allow"] = ", ".join(allowed)
                return response
            return self._not_found(method, request.url.path, docs_url)
        operation, params = found

        body: Any = None
        if method in ("POST", "PUT", "PATCH"):
            raw = await request.body()
            if raw:
                try:
                    body = json.loads(raw)
                except json.JSONDecodeError:
                    return error_response(400, "Request body is not valid JSON")
            errors = self._validate_body(operation, body)
            if errors:
                return error_response(
                    422, "Request body does not match the API spec", details=errors
                )

        status, payload = self.dispatch(operation, params, dict(request.query_params), body)
        if method == "HEAD" or payload is None or status == 204:
            return Response(status_code=status)
        if status >= 400:
            message = payload.get("error") if isinstance(payload, dict) else None
            return error_response(status, message)
        return JSONResponse(payload, status_code=status)

    # ------------------------------------------------------------------ dispatch

    def dispatch(
        self,
        operation: Operation,
        params: dict[str, str],
        query: dict[str, str],
        body: Any,
    ) -> tuple[int, Any]:
        resource = operation.resource
        if resource is None or operation.kind == "custom":
            return self._custom(operation, params, query)

        parent_id = None
        if resource.parent is not None and resource.parent_param:
            parent_id = params.get(resource.parent_param)
            if parent_id is not None and not self.store.exists(resource.parent, parent_id):
                return 404, {"error": f"{resource.parent.singular.capitalize()} not found"}
        record_id = params.get(resource.id_param) if resource.id_param else None
        not_found = 404, {"error": f"{resource.singular.capitalize()} not found"}
        success = operation.response_status if 200 <= operation.response_status < 300 else 200

        if operation.kind == "list":
            records = self.store.list(resource, parent_id)
            return success, self._list_payload(operation, records, query)

        if operation.kind == "read":
            record = self.store.get(resource, record_id or "", parent_id)
            return (success, _wrap_item(record, operation.response_schema)) if record else not_found

        if operation.kind == "create":
            data = _unwrap_body(body if body is not None else {}, operation.request_schema)
            if not isinstance(data, dict):
                return 400, {"error": "Request body must be a JSON object"}
            if parent_id is not None and resource.parent is not None:
                parent = self.store.get(resource.parent, parent_id)
                if parent:
                    link_parent(data, resource, parent)
            record = self.store.create(resource, data, parent_id, operation.request_schema)
            status = operation.response_status if operation.response_status != 200 else 201
            return status, _wrap_item(record, operation.response_schema)

        if operation.kind == "update":
            data = _unwrap_body(body if body is not None else {}, operation.request_schema)
            if not isinstance(data, dict):
                return 400, {"error": "Request body must be a JSON object"}
            record = self.store.update(
                resource, record_id or "", data, parent_id, partial=operation.method == "PATCH"
            )
            return (success, _wrap_item(record, operation.response_schema)) if record else not_found

        if operation.kind == "delete":
            if not self.store.delete(resource, record_id or "", parent_id):
                return not_found
            if operation.response_schema is None:
                return (204 if success == 200 else success), None
            return success, self._generate(operation, params, query)

        return self._custom(operation, params, query)

    def _custom(
        self, operation: Operation, params: dict[str, str], query: dict[str, str]
    ) -> tuple[int, Any]:
        status = operation.response_status
        if operation.response_schema is None:
            return status, None
        # Responses made of a known resource reuse real records, e.g. GET /users/me.
        same = self._resource_with_schema(operation.response_schema)
        if same is not None:
            records = self.store.list(same)
            if records:
                return status, records[_stable_index(operation, params, len(records))]
        same = self._resource_with_schema(array_items(operation.response_schema))
        if same is not None and operation.response_schema.get("type") == "array":
            return status, self.store.list(same)[:DEFAULT_PAGE_SIZE]
        return status, self._generate(operation, params, query)

    def _generate(self, operation: Operation, params: dict[str, str], query: dict[str, str]) -> Any:
        """Generate a response; the same URL always gets the same answer."""
        key = f"{operation.method} {operation.path} {sorted(params.items())}"
        key += f" {sorted(query.items())}"
        self.faker.reseed(self.config.seed + zlib.crc32(key.encode()))
        hint = next((s for s in reversed(operation.path.split("/")) if s and "{" not in s), "")
        return self.faker.generate(operation.response_schema, hint=hint)

    def _resource_with_schema(self, schema: dict[str, Any] | None) -> Resource | None:
        if not schema:
            return None
        schema = flatten(schema)
        if not schema.get("properties"):
            return None
        for resource in self.api.resources.values():
            if resource.schema == schema:
                return resource
        return None

    # ------------------------------------------------------------------ lists

    def _list_payload(
        self, operation: Operation, records: list[dict[str, Any]], query: dict[str, str]
    ) -> Any:
        records = _filter(records, query)
        records = _sort(records, query)
        total = len(records)
        page_records, meta = _paginate(records, query)
        meta["total"] = total

        schema = operation.response_schema
        key = array_wrapper_key(schema)
        if not schema or key is None:
            return page_records

        self.faker.reseed(self.config.seed + zlib.crc32(operation.path.encode()))
        envelope = self.faker.generate(schema, hint=operation.path)
        if not isinstance(envelope, dict):
            return page_records
        envelope[key] = page_records
        _fill_page_fields(envelope, meta, len(page_records))
        for nested in ("meta", "pagination", "page_info", "pageInfo", "paging"):
            if isinstance(envelope.get(nested), dict):
                _fill_page_fields(envelope[nested], meta, len(page_records))
        return envelope

    # ------------------------------------------------------------------ helpers

    def wrap_item(self, record: dict[str, Any] | None, schema: dict[str, Any] | None) -> Any:
        return _wrap_item(record, schema)

    def _validate_body(self, operation: Operation, body: Any) -> list[str]:
        if not self.config.validate_requests or operation.request_schema is None:
            return []
        schema = operation.request_schema
        if operation.method == "PATCH":  # partial updates: nothing is required
            schema = {key: value for key, value in schema.items() if key != "required"}
        return validate(body if body is not None else {}, schema, for_request=True)

    def _not_found(self, method: str, path: str, docs_url: str) -> Response:
        base = self.api.base_path
        if method == "GET" and path in ("", "/", base, base + "/"):
            return JSONResponse(
                {
                    "message": f"api-mock-ai is serving '{self.api.title}'",
                    "docs": docs_url,
                    "resources": [
                        self.api.base_path + resource.key
                        for resource in self.api.resources_by_depth()
                    ],
                }
            )
        return error_response(
            404, f"No route matches {method} {path}", hint=f"See {docs_url} for all routes"
        )


# ---------------------------------------------------------------------- list helpers


def _filter(records: list[dict[str, Any]], query: dict[str, str]) -> list[dict[str, Any]]:
    """``?status=active`` keeps matching records; ``?q=ali`` searches all text fields."""
    for name, wanted in query.items():
        if name in RESERVED_PARAMS:
            continue
        if records and not any(name in record for record in records):
            continue  # not a field, e.g. an API key in the query string
        wanted_lower = wanted.lower()
        records = [r for r in records if _as_text(r.get(name)) == wanted_lower]

    term = next((query[p] for p in SEARCH_PARAMS if query.get(p)), None)
    if term:
        term = term.lower()
        records = [
            r for r in records if any(isinstance(v, str) and term in v.lower() for v in r.values())
        ]
    return records


def _sort(records: list[dict[str, Any]], query: dict[str, str]) -> list[dict[str, Any]]:
    """``?sort=price``, ``?sort=-price`` or ``?sort_by=price&order=desc``."""
    field = next((query[p] for p in SORT_PARAMS if query.get(p)), None)
    if not field:
        return records
    descending = field.startswith("-") or query.get("order", "").lower() == "desc"
    field = field.lstrip("-+")
    present = [r for r in records if r.get(field) is not None]
    missing = [r for r in records if r.get(field) is None]
    try:
        present.sort(key=lambda r: r[field], reverse=descending)
    except TypeError:
        present.sort(key=lambda r: str(r[field]), reverse=descending)
    return present + missing


def _paginate(
    records: list[dict[str, Any]], query: dict[str, str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    limit = next((_positive_int(query[p]) for p in LIMIT_PARAMS if p in query), None)
    offset = next((_positive_int(query[p]) for p in OFFSET_PARAMS if p in query), None) or 0
    page = _positive_int(query["page"]) if "page" in query else None
    if page:
        limit = limit or DEFAULT_PAGE_SIZE
        offset = (page - 1) * limit
    sliced = records[offset : offset + limit] if limit else records[offset:]
    return sliced, {"limit": limit, "offset": offset, "page": page}


def _fill_page_fields(target: dict[str, Any], meta: dict[str, Any], page_size: int) -> None:
    total, limit, offset = meta["total"], meta["limit"] or page_size, meta["offset"]
    has_more = offset + page_size < total
    values = {
        "total": total,
        "count": total,
        "totalcount": total,
        "totalitems": total,
        "totalresults": total,
        "totalrecords": total,
        "page": meta["page"] or (offset // limit + 1 if limit else 1),
        "currentpage": meta["page"] or (offset // limit + 1 if limit else 1),
        "pagenumber": meta["page"] or (offset // limit + 1 if limit else 1),
        "limit": limit,
        "perpage": limit,
        "pagesize": limit,
        "size": limit,
        "offset": offset,
        "skip": offset,
        "pages": math.ceil(total / limit) if limit else 1,
        "totalpages": math.ceil(total / limit) if limit else 1,
        "pagecount": math.ceil(total / limit) if limit else 1,
        "hasmore": has_more,
        "hasnext": has_more,
        "hasnextpage": has_more,
        "hasprevious": offset > 0,
        "hasprev": offset > 0,
        "haspreviouspage": offset > 0,
    }
    for name in list(target):
        normalized = name.replace("_", "").lower()
        if normalized in values:
            target[name] = values[normalized]
        elif normalized in ("next", "nexturl", "nextpage", "nextcursor"):
            target[name] = f"?offset={offset + limit}&limit={limit}" if has_more else None
        elif normalized in ("previous", "prev", "previousurl", "prevurl", "previouspage"):
            target[name] = f"?offset={max(offset - limit, 0)}&limit={limit}" if offset else None


def _wrap_item(record: dict[str, Any] | None, schema: dict[str, Any] | None) -> Any:
    key = item_wrapper_key(schema)
    return {key: record} if key and record is not None else record


def _unwrap_body(body: Any, schema: dict[str, Any] | None) -> Any:
    key = item_wrapper_key(schema)
    if key and isinstance(body, dict) and isinstance(body.get(key), dict):
        return body[key]
    return body


def _as_text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else str(value).lower()


def _positive_int(value: str) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _stable_index(operation: Operation, params: dict[str, str], size: int) -> int:
    key = f"{operation.method} {operation.path} {sorted(params.items())}"
    return zlib.crc32(key.encode()) % size
