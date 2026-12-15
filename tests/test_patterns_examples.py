from __future__ import annotations

import random
import re

import pytest

from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.generate.regex_gen import from_pattern, matches
from api_mock_ai.validation import validate

PATTERNS = [
    r"^[A-Z]{3}-\d{4}$",
    r"^\+92 3\d{2} \d{7}$",
    r"^(PK|IN)\d{2}[A-Z]{4}\d{16}$",
    r"^[a-z]+@example\.(com|org)$",
    r"^\w{3,8}$",
    r"^[^0-9]{4}$",
    r"^\d+(\.\d{1,2})?$",
    r"^(?:[A-F0-9]{2}:){5}[A-F0-9]{2}$",
    r"INV-\d+",
]


@pytest.mark.parametrize("pattern", PATTERNS)
def test_regex_generator_matches(pattern):
    rng = random.Random(0)
    for _ in range(25):
        value = from_pattern(pattern, rng)
        assert value is not None
        assert re.search(pattern, value), value


@pytest.mark.parametrize("pattern", [r"^(?=a)abc$", r"(a)\1", r"(?<!x)y", "["])
def test_regex_generator_gives_up_cleanly(pattern):
    assert from_pattern(pattern, random.Random(0)) is None


def test_matches_ignores_invalid_patterns():
    assert matches("[", "anything")
    assert not matches(r"^\d+$", "abc")


def test_pattern_wins_over_field_name():
    gen = FakerGenerator(locale="pk", seed=1)
    schema = {"type": "string", "pattern": r"^\+92\d{10}$"}
    for _ in range(20):
        assert re.fullmatch(r"\+92\d{10}", gen.generate(schema, field="phone"))


def test_realistic_value_kept_when_it_matches():
    gen = FakerGenerator(seed=1)
    value = gen.generate({"type": "string", "pattern": "@"}, field="email")
    assert re.fullmatch(r"[a-z]+\.[a-z]+\d+@[\w.]+", value)


def test_pattern_respects_length():
    gen = FakerGenerator(seed=2)
    schema = {"type": "string", "pattern": r"^[A-Z]+$", "minLength": 4, "maxLength": 6}
    for _ in range(20):
        value = gen.generate(schema, field="code")
        assert re.fullmatch(r"[A-Z]{4,6}", value), value


def test_unsupported_pattern_falls_back():
    gen = FakerGenerator(seed=3)
    assert isinstance(gen.generate({"type": "string", "pattern": r"(a)\1"}, field="x"), str)


def test_examples_list_used_as_choices():
    gen = FakerGenerator(seed=4)
    schema = {"type": "string", "examples": ["draft", "sent", "paid"]}
    values = {gen.generate(schema, field="stage") for _ in range(40)}
    assert values == {"draft", "sent", "paid"}


def test_code_like_example_keeps_its_shape():
    gen = FakerGenerator(seed=5)
    values = {gen.generate({"type": "string", "example": "INV-2041"}, field="invoiceNo")
              for _ in range(10)}  # fmt: skip
    assert all(re.fullmatch(r"[A-Z]{3}-[1-9]\d{3}", v) for v in values)
    assert len(values) > 5


def test_text_example_is_used_as_is():
    gen = FakerGenerator(seed=6)
    schema = {"type": "string", "example": "Leave at the back door"}
    assert gen.generate(schema, field="instructions") == "Leave at the back door"


def test_field_name_beats_example():
    gen = FakerGenerator(seed=7)
    value = gen.generate({"type": "string", "example": "someone@example.com"}, field="email")
    assert value != "someone@example.com" and "@" in value


def test_numeric_examples_set_the_range():
    gen = FakerGenerator(seed=8)
    for _ in range(30):
        assert 20 <= gen.generate({"type": "integer", "example": 40}, field="widgets") <= 60
        assert 1.5 <= gen.generate({"type": "number", "examples": [1.5, 4.5]}, field="dose") <= 4.5


def test_bounds_still_win_over_examples():
    gen = FakerGenerator(seed=9)
    schema = {"type": "integer", "example": 1000, "maximum": 10}
    assert all(gen.generate(schema, field="widgets") <= 10 for _ in range(30))


def test_objects_with_patterns_validate():
    schema = {
        "type": "object",
        "required": ["code", "phone", "sku"],
        "properties": {
            "code": {"type": "string", "pattern": r"^[A-Z]{3}-\d{4}$"},
            "phone": {"type": "string", "pattern": r"^\+44 7\d{3} \d{6}$"},
            "sku": {"type": "string", "example": "SKU-00042", "maxLength": 12},
        },
    }
    gen = FakerGenerator(seed=10)
    for _ in range(20):
        assert validate(gen.generate(schema), schema) == []
