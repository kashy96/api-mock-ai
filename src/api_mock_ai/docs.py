"""Data for the built-in API documentation page (``/docs``).

The page itself is a static HTML file (``static/docs.html``). It loads the
payload built here from ``/__mock__/routes``: every operation with its
parameters, schemas and *live* examples taken from the running mock, so the
documentation always shows the data the mock really returns.
"""

from __future__ import annotations

import re
import zlib
from typing import TYPE_CHECKING, Any

from api_mock_ai import __version__
from api_mock_ai.generate import link_record
from api_mock_ai.generate.locales import describe_locale
from api_mock_ai.spec.model import Operation
from api_mock_ai.spec.schema import flatten

if TYPE_CHECKING:
    from api_mock_ai.server import Responder


def build_docs_payload(responder: Responder, openapi_url: str) -> dict[str, Any]:
    api, store, config = responder.api, responder.store, responder.config
    samples = sample_path_params(responder)
    in_spec_order = sorted(api.operations, key=lambda op: op.index)
    tag_order = [str(tag.get("name")) for tag in api.tags]
    for operation in in_spec_order:
        for tag in operation.tags:
            if tag not in tag_order:
                tag_order.append(tag)
    descriptions = {str(tag.get("name")): tag.get("description", "") for tag in api.tags}

    operations = sorted(in_spec_order, key=lambda op: tag_order.index(op.tags[0]))
    counts = {key: len(records) for key, records in store.snapshot().items()}
    return {
        "title": api.title,
        "version": api.version,
        "description": api.description,
        "basePath": api.base_path,
        "openapiUrl": openapi_url,
        "tool": {"name": "api-mock-ai", "version": __version__},
        "data": {
            "source": f"AI ({config.model})" if config.use_ai else "Faker",
            "locale": config.locale,
            "localeDescription": describe_locale(config.locale),
            "count": config.count,
            "seed": config.seed,
        },
        "tags": [{"name": name, "description": descriptions.get(name, "")} for name in tag_order],
        "resources": [
            {
                "name": resource.name,
                "path": api.base_path + resource.key,
                "idField": resource.id_field,
                "parent": resource.parent.name if resource.parent else None,
                "count": counts.get(resource.key, 0),
            }
            for resource in api.resources_by_depth()
        ],
        "securitySchemes": api.security_schemes,
        "schemas": api.schemas,
        "operations": [_operation(responder, op, samples) for op in operations],
    }


def _operation(responder: Responder, op: Operation, samples: dict[str, str]) -> dict[str, Any]:
    api = responder.api
    params = {
        p["name"]: samples.get(p["name"]) or _param_example(responder, p)
        for p in op.parameters
        if p.get("in") == "path" and p.get("name")
    }
    for name in _template_params(op.path):  # parameters used but not declared
        params.setdefault(name, samples.get(name, "1"))

    security = op.security if op.security is not None else api.security
    return {
        "id": _slug(f"{op.method} {op.path}"),
        "method": op.method,
        "path": op.path,
        "fullPath": api.base_path + op.path,
        "summary": op.summary,
        "description": op.description,
        "tags": op.tags,
        "deprecated": op.deprecated,
        "kind": op.kind,
        "resource": op.resource.name if op.resource else None,
        "parent": op.resource.parent.name if op.resource and op.resource.parent else None,
        "security": sorted({name for requirement in security for name in requirement}),
        "parameters": [
            {
                "name": p.get("name"),
                "in": p.get("in"),
                "required": bool(p.get("required")) or p.get("in") == "path",
                "description": p.get("description", ""),
                "schema": p.get("schema") or {},
                "example": params.get(p.get("name")) if p.get("in") == "path" else p.get("example"),
            }
            for p in op.parameters
            if p.get("in") in ("path", "query", "header")
        ],
        "requestBody": (
            {
                "required": op.request_required,
                "schema": op.request_schema,
                "example": _request_example(responder, op),
            }
            if op.request_schema
            else None
        ),
        "responses": op.responses,
        "successStatus": op.response_status,
        "example": _response_example(responder, op, params),
    }


def sample_path_params(responder: Responder) -> dict[str, str]:
    """Path parameter values that point at real records.

    Deepest resources go first, so ``accountId`` is the account that owns the
    sample ``transactionId`` and both example URLs work.
    """
    samples: dict[str, str] = {}
    store = responder.store
    for resource in sorted(responder.api.resources.values(), key=lambda r: -r.depth):
        entry = store.first_entry(resource)
        if entry is None:
            continue
        if resource.id_param:
            samples.setdefault(resource.id_param, str(entry["data"].get(resource.id_field)))
        if resource.parent_param and entry["parent"] is not None:
            samples.setdefault(resource.parent_param, str(entry["parent"]))
    return samples


def _param_example(responder: Responder, param: dict[str, Any]) -> str:
    if "example" in param:
        return str(param["example"])
    value = responder.faker.generate(param.get("schema") or {}, field=param.get("name", ""))
    return str(value)


def _request_example(responder: Responder, op: Operation) -> Any:
    schema = _without_read_only(op.request_schema or {})
    responder.faker.reseed(
        responder.config.seed + zlib.crc32(f"req {op.method} {op.path}".encode())
    )
    hint = op.resource.name if op.resource else op.path
    example = responder.faker.generate(schema, hint=hint)
    if isinstance(example, dict):  # e.g. beneficiaryId -> a beneficiary that exists
        link_record(responder.api, responder.store.seed_view(), responder.faker, example, schema)
    return example


def _response_example(
    responder: Responder, op: Operation, params: dict[str, str]
) -> dict[str, Any] | None:
    """Ask the mock itself, without changing any data."""
    try:
        if op.kind == "list":
            status, body = responder.dispatch(op, params, {"limit": "2"}, None)
        elif op.kind in ("read", "custom"):
            status, body = responder.dispatch(op, params, {}, None)
        elif op.kind in ("create", "update"):
            resource = op.resource
            assert resource is not None
            entry = responder.store.first_entry(resource)
            body = responder.wrap_item(entry["data"] if entry else None, op.response_schema)
            status = op.response_status if op.kind == "update" or op.response_status != 200 else 201
        else:  # delete
            status, body = (op.response_status if op.response_schema else 204), None
    except Exception:  # examples are best effort; the docs must always load
        return None
    return {"status": status, "body": body}


def _without_read_only(schema: dict[str, Any]) -> dict[str, Any]:
    schema = flatten(schema)
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return schema
    kept = {
        name: prop
        for name, prop in properties.items()
        if not (isinstance(prop, dict) and prop.get("readOnly"))
    }
    return {**schema, "properties": kept}


def _template_params(path: str) -> list[str]:
    return re.findall(r"\{([^{}]+)\}", path)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
