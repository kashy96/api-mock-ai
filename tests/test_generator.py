from __future__ import annotations

import re
from datetime import date

import pytest

from api_mock_ai.config import MockConfig
from api_mock_ai.errors import GenerationError
from api_mock_ai.generate import build_seed
from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.spec.loader import load_spec, resolve_refs
from api_mock_ai.spec.model import build_model
from api_mock_ai.validation import validate
from tests.conftest import ECOMMERCE, PETSTORE


@pytest.fixture
def gen() -> FakerGenerator:
    return FakerGenerator(seed=1)


def test_same_seed_same_data():
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
    }
    assert FakerGenerator(seed=7).generate(schema) == FakerGenerator(seed=7).generate(schema)


def test_unknown_locale():
    with pytest.raises(GenerationError, match="Unknown locale"):
        FakerGenerator(locale="xx_XX")


def test_enum_and_const(gen):
    assert gen.generate({"type": "string", "enum": ["a", "b"]}) in {"a", "b"}
    assert gen.generate({"const": 5}) == 5


@pytest.mark.parametrize(
    ("fmt", "pattern"),
    [
        ("email", r"^[^@\s]+@[^@\s]+\.[a-z]+$"),
        ("uuid", r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}$"),
        ("date", r"^\d{4}-\d{2}-\d{2}$"),
        ("date-time", r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"),
        ("uri", r"^https?://"),
        ("ipv4", r"^\d+\.\d+\.\d+\.\d+$"),
    ],
)
def test_string_formats(gen, fmt, pattern):
    assert re.match(pattern, gen.generate({"type": "string", "format": fmt}))


@pytest.mark.parametrize("field", ["dateOfBirth", "birth_date", "dob", "birthday"])
@pytest.mark.parametrize("fmt", [None, "date"])
def test_birth_dates_are_adults(gen, field, fmt):
    schema = {"type": "string", "format": fmt} if fmt else {"type": "string"}
    today = date.today()
    for _ in range(20):
        born = date.fromisoformat(gen.generate(schema, field=field))
        age = (today - born).days / 365.25
        assert 18 <= age <= 81


def test_numbers_respect_bounds(gen):
    for _ in range(50):
        assert 3 <= gen.generate({"type": "integer", "minimum": 3, "maximum": 4}) <= 4
        price = gen.generate({"type": "number", "minimum": 0.5, "maximum": 1}, field="price")
        assert 0.5 <= price <= 1
        assert gen.generate({"type": "integer", "minimum": 0, "exclusiveMinimum": True}) >= 1


def test_string_length_limits(gen):
    for _ in range(20):
        value = gen.generate(
            {"type": "string", "minLength": 5, "maxLength": 8}, field="description"
        )
        assert 5 <= len(value) <= 8


def test_array_limits(gen):
    for _ in range(20):
        value = gen.generate(
            {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 4}
        )
        assert 2 <= len(value) <= 4


def test_field_names_drive_realism(gen):
    person = gen.generate(
        {
            "type": "object",
            "properties": {
                "firstName": {"type": "string"},
                "lastName": {"type": "string"},
                "email": {"type": "string", "format": "email"},
                "price": {"type": "number"},
                "createdAt": {"type": "string"},
                "avatarUrl": {"type": "string"},
            },
        },
        hint="users",
    )
    # The email belongs to the same person as the name.
    assert person["email"].startswith(person["firstName"].lower()[:3])
    assert isinstance(person["price"], float)
    assert re.match(r"^\d{4}-\d{2}-\d{2}T", person["createdAt"])
    assert person["avatarUrl"].startswith("https://")


def test_name_depends_on_resource(gen):
    schema = {"type": "object", "properties": {"name": {"type": "string"}}}
    assert " " in gen.generate(schema, hint="users")["name"]  # "First Last"
    assert gen.generate(schema, hint="categories")["name"][0].isupper()


def test_pakistan_locale_uses_local_data():
    gen = FakerGenerator(locale="en_PK", seed=3)
    schema = {
        "type": "object",
        "properties": {"phone": {"type": "string"}, "city": {"type": "string"}},
    }
    value = gen.generate(schema)
    assert value["phone"].startswith("+92 3")
    assert value["city"] in {
        "Lahore",
        "Karachi",
        "Islamabad",
        "Rawalpindi",
        "Faisalabad",
        "Multan",
        "Peshawar",
        "Quetta",
        "Sialkot",
        "Gujranwala",
        "Hyderabad",
        "Bahawalpur",
        "Sargodha",
        "Abbottabad",
        "Sukkur",
    }


def test_allof_oneof(gen):
    value = gen.generate(
        {
            "allOf": [
                {"type": "object", "properties": {"a": {"type": "integer"}}},
                {"properties": {"b": {"oneOf": [{"type": "null"}, {"type": "boolean"}]}}},
            ]
        }
    )
    assert isinstance(value["a"], int) and isinstance(value["b"], bool)


def test_deep_recursion_terminates(gen):
    node: dict = {"type": "object", "properties": {}}
    node["properties"]["child"] = node  # self-referencing schema
    assert isinstance(gen.generate(node), dict)


@pytest.mark.parametrize("spec_path", [PETSTORE, ECOMMERCE])
def test_seed_data_matches_schemas(spec_path):
    spec = resolve_refs(load_spec(spec_path))
    api = build_model(spec)
    seed = build_seed(api, MockConfig(count=8))
    for key, resource in api.resources.items():
        if resource.parent is None:
            assert len(seed[key]) == 8
        else:  # 2 to 4 children for each of the 8 parents
            assert 16 <= len(seed[key]) <= 32
        for entry in seed[key]:
            assert validate(entry["data"], resource.schema) == []


def test_ids_and_relations():
    api = build_model(resolve_refs(load_spec(ECOMMERCE)))
    seed = build_seed(api, MockConfig(count=6))
    users = {entry["data"]["id"] for entry in seed["/users"]}
    products = {entry["data"]["id"]: entry["data"] for entry in seed["/products"]}
    categories = {entry["data"]["id"]: entry["data"] for entry in seed["/categories"]}

    assert [entry["data"]["id"] for entry in seed["/products"]] == [1, 2, 3, 4, 5, 6]
    for entry in seed["/users/{userId}/orders"]:
        order = entry["data"]
        assert order["userId"] in users and entry["parent"] == order["userId"]
        for line in order["items"]:  # nested foreign keys point at real products
            assert line["productId"] in products
            assert line["unitPrice"] == products[line["productId"]]["price"]
    for product in products.values():  # embedded objects are copies of real records
        assert product["category"] == categories[product["category"]["id"]]


def test_every_parent_has_several_children():
    api = build_model(resolve_refs(load_spec(ECOMMERCE)))
    seed = build_seed(api, MockConfig(count=10))
    per_user: dict = {}
    for entry in seed["/users/{userId}/orders"]:
        per_user[entry["parent"]] = per_user.get(entry["parent"], 0) + 1
    assert len(per_user) == 10
    assert all(2 <= n <= 5 for n in per_user.values())


def test_order_totals_match_line_items():
    api = build_model(resolve_refs(load_spec(ECOMMERCE)))
    seed = build_seed(api, MockConfig(count=5))
    for entry in seed["/users/{userId}/orders"]:
        order = entry["data"]
        expected = sum(line["quantity"] * line["unitPrice"] for line in order["items"])
        assert order["total"] == round(expected, 2)
