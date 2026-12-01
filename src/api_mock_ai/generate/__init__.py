"""Build the seed dataset the mock server starts with.

Seed data maps each resource key to a list of entries::

    {"/users": [{"data": {...}, "parent": None}, ...],
     "/users/{userId}/orders": [{"data": {...}, "parent": "3"}, ...]}

``parent`` is the id of the owning record for nested resources, so
``GET /users/3/orders`` only returns orders that belong to user 3.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from api_mock_ai.config import MockConfig
from api_mock_ai.errors import GenerationError
from api_mock_ai.generate.cache import cache_path, load_cached, save_cached
from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.generate.llm_gen import LLMGenerator
from api_mock_ai.spec.model import ApiModel, Resource, singularize
from api_mock_ai.spec.schema import flatten

logger = logging.getLogger("api_mock_ai")

SeedData = dict[str, list[dict[str, Any]]]


def load_or_build_seed(api: ApiModel, spec: dict[str, Any], config: MockConfig) -> SeedData:
    """Return seed data, using the on-disk cache for AI-generated data."""
    if not config.use_ai:
        return build_seed(api, config)

    path = cache_path(spec, config)
    if not config.refresh:
        cached = load_cached(path)
        if cached is not None:
            logger.info("Loaded AI-generated data from cache: %s", path)
            return cached

    data = build_seed(api, config)
    save_cached(path, data)
    logger.info("Saved AI-generated data to cache: %s", path)
    return data


def build_seed(api: ApiModel, config: MockConfig, llm: LLMGenerator | None = None) -> SeedData:
    """Generate ``config.count`` records for every resource and link them together."""
    faker = FakerGenerator(locale=config.locale, seed=config.seed)
    if config.use_ai and llm is None:
        llm = LLMGenerator(config.model or "", faker, api_title=api.title)

    seed: SeedData = {}
    for resource in api.resources_by_depth():
        parents = seed.get(resource.parent.key, []) if resource.parent else []
        # Nested records belong to a parent: every account gets a few transactions,
        # instead of `count` transactions spread one per account.
        owners = [p for p in parents for _ in range(_children_per_parent(config.count, faker))]
        records = _generate_records(resource, len(owners) or config.count, faker, llm)
        entries = []
        for index, record in enumerate(records):
            record[resource.id_field] = make_id(resource, index + 1, faker)
            parent_id = None
            if resource.parent is not None and parents:
                parent_entry = owners[index] if index < len(owners) else parents[0]
                parent_id = str(parent_entry["data"][resource.parent.id_field])
                link_parent(record, resource, parent_entry["data"])
            entries.append({"data": record, "parent": parent_id})
        seed[resource.key] = entries

    link_foreign_keys(api, seed, faker)
    for entries in seed.values():
        for entry in entries:
            recompute_totals(entry["data"])
    return seed


def _children_per_parent(count: int, faker: FakerGenerator) -> int:
    """Between a quarter and a half of ``count`` (2 to 5 for the default of 10)."""
    if count <= 0:
        return 0
    return faker.random.randint(max(1, count // 4), max(1, count // 2))


def _generate_records(
    resource: Resource, count: int, faker: FakerGenerator, llm: LLMGenerator | None
) -> list[dict[str, Any]]:
    if llm is not None and count > 0:
        try:
            return llm.generate_records(resource.name, resource.schema, count, resource.id_field)
        except GenerationError as exc:
            logger.warning("%s Falling back to Faker for '%s'.", exc, resource.name)
    records = []
    for _ in range(count):
        value = faker.generate(resource.schema, hint=resource.name)
        records.append(value if isinstance(value, dict) else {"value": value})
    return records


def make_id(resource: Resource, number: int, faker: FakerGenerator) -> Any:
    """Integer ids count up from 1; string ids are UUIDs."""
    id_schema = (resource.schema.get("properties") or {}).get(resource.id_field) or {}
    if id_schema.get("type") in ("integer", "number"):
        return number
    return faker.uuid()


def next_id(resource: Resource, existing: list[Any], faker: FakerGenerator) -> Any:
    id_schema = (resource.schema.get("properties") or {}).get(resource.id_field) or {}
    if id_schema.get("type") in ("integer", "number"):
        numbers = [value for value in existing if isinstance(value, (int, float))]
        return int(max(numbers, default=0)) + 1
    return faker.uuid()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def link_parent(record: dict[str, Any], resource: Resource, parent: dict[str, Any]) -> None:
    """Set e.g. ``order.userId`` to the id of the user the order belongs to."""
    assert resource.parent is not None
    properties = resource.schema.get("properties") or {}
    parent_singular = resource.parent.singular
    for candidate in (
        resource.parent_param,
        f"{parent_singular}Id",
        f"{parent_singular}_id",
    ):
        if candidate and candidate in properties:
            record[candidate] = parent[resource.parent.id_field]
            return


def link_foreign_keys(api: ApiModel, seed: SeedData, faker: FakerGenerator) -> None:
    """Point ``categoryId``-style fields and embedded objects at real records.

    * ``categoryId: 7``         -> the id of an existing category
    * ``category: {id, name}``  -> a copy of an existing category record

    Nested values are linked too, e.g. ``order.items[].productId``.
    """
    by_name: dict[str, Resource] = {}
    for resource in api.resources_by_depth():
        by_name.setdefault(resource.singular.lower(), resource)
        by_name.setdefault(resource.name.lower(), resource)

    for resource in api.resources.values():
        skip = {resource.key} | ({resource.parent.key} if resource.parent else set())
        for entry in seed.get(resource.key, []):
            _link_object(
                entry["data"],
                resource.schema,
                by_name,
                seed,
                faker,
                skip,
                id_field=resource.id_field,
                depth=0,
            )


def link_record(
    api: ApiModel,
    seed: SeedData,
    faker: FakerGenerator,
    record: dict[str, Any],
    schema: dict[str, Any],
) -> None:
    """Link one free-standing record (e.g. an example request body) to real records."""
    _link_object(
        record, schema, _resources_by_name(api), seed, faker, set(), id_field=None, depth=0
    )


def _resources_by_name(api: ApiModel) -> dict[str, Resource]:
    by_name: dict[str, Resource] = {}
    for resource in api.resources_by_depth():
        by_name.setdefault(resource.singular.lower(), resource)
        by_name.setdefault(resource.name.lower(), resource)
    return by_name


def _link_object(
    data: dict[str, Any],
    schema: dict[str, Any],
    by_name: dict[str, Resource],
    seed: SeedData,
    faker: FakerGenerator,
    skip: set[str],
    *,
    id_field: str | None,
    depth: int,
) -> None:
    if depth > 3:
        return
    properties: dict[str, Any] = flatten(schema).get("properties") or {}
    for prop, prop_schema in properties.items():
        if prop == id_field or prop not in data or not isinstance(prop_schema, dict):
            continue
        prop_schema = flatten(prop_schema)
        target, embedded = _target_resource(prop, prop_schema, by_name)
        if target is not None and target.key not in skip and seed.get(target.key):
            chosen = faker.random.choice([entry["data"] for entry in seed[target.key]])
            if embedded:
                data[prop] = _embed(chosen, prop_schema)
            else:
                data[prop] = chosen[target.id_field]
                _copy_price(data, chosen)
            continue
        value = data[prop]
        if isinstance(value, dict):
            _link_object(
                value, prop_schema, by_name, seed, faker, skip, id_field=None, depth=depth + 1
            )
        elif isinstance(value, list) and isinstance(prop_schema.get("items"), dict):
            for item in value:
                if isinstance(item, dict):
                    _link_object(
                        item,
                        prop_schema["items"],
                        by_name,
                        seed,
                        faker,
                        skip,
                        id_field=None,
                        depth=depth + 1,
                    )


TOTAL_FIELDS = ("total", "subtotal", "totalAmount", "total_amount", "amount", "grandTotal")
QUANTITY_FIELDS = ("quantity", "qty", "count")
PRICE_FIELDS = ("unitPrice", "unit_price", "price")


def recompute_totals(record: dict[str, Any]) -> None:
    """Make ``total`` equal the sum of its line items (quantity x unit price)."""
    lines = next(
        (
            value
            for value in record.values()
            if isinstance(value, list) and value and all(isinstance(v, dict) for v in value)
        ),
        None,
    )
    if not lines:
        return
    total = 0.0
    for line in lines:
        quantity = next(
            (line[k] for k in QUANTITY_FIELDS if isinstance(line.get(k), (int, float))), None
        )
        price = next((line[k] for k in PRICE_FIELDS if isinstance(line.get(k), (int, float))), None)
        if quantity is None or price is None:
            return
        total += quantity * price
    for key in TOTAL_FIELDS:
        if isinstance(record.get(key), (int, float)):
            record[key] = round(total, 2)
            return


def _copy_price(data: dict[str, Any], target: dict[str, Any]) -> None:
    """An order line for a product should cost what the product costs."""
    price = target.get("price")
    if isinstance(price, (int, float)):
        for key in ("unitPrice", "unit_price", "price"):
            if key in data and isinstance(data[key], (int, float)):
                data[key] = price


def _target_resource(
    prop: str, schema: dict[str, Any], by_name: dict[str, Resource]
) -> tuple[Resource | None, bool]:
    lower = prop.lower()
    is_object = schema.get("type") == "object" or "properties" in schema
    if is_object:
        return by_name.get(singularize(lower)) or by_name.get(lower), True
    for suffix in ("_id", "id"):
        if lower.endswith(suffix) and len(lower) > len(suffix):
            base = lower[: -len(suffix)].rstrip("_")
            return by_name.get(base) or by_name.get(singularize(base)), False
    return None, False


def _embed(record: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    properties = schema.get("properties")
    if not properties:
        return dict(record)
    return {key: record[key] for key in properties if key in record}
