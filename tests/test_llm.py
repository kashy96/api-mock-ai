"""AI generation tests use a fake completion function, so no API key is needed."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from api_mock_ai.config import MockConfig
from api_mock_ai.errors import GenerationError
from api_mock_ai.generate import build_seed, load_or_build_seed
from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.generate.llm_gen import LLMGenerator, extract_json_array
from api_mock_ai.spec.loader import load_spec, resolve_refs
from api_mock_ai.spec.model import build_model
from tests.conftest import PETSTORE

PET = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "species": {"type": "string", "enum": ["dog", "cat"]},
        "age": {"type": "integer", "minimum": 0},
    },
}


def fake_completion(records):
    calls = []

    def complete(**kwargs):
        calls.append(kwargs)
        content = json.dumps(records)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    complete.calls = calls
    return complete


def test_extract_json_array_variants():
    assert extract_json_array('[{"a": 1}]') == [{"a": 1}]
    assert extract_json_array('```json\n[{"a": 1}]\n```') == [{"a": 1}]
    assert extract_json_array('Sure! Here you go: [{"a": 1}] Enjoy.') == [{"a": 1}]
    assert extract_json_array('{"records": [{"a": 1}]}') == [{"a": 1}]
    with pytest.raises(GenerationError):
        extract_json_array("I cannot do that.")


def test_valid_values_are_kept_and_invalid_ones_repaired():
    completion = fake_completion(
        [
            {"name": "Biscuit", "species": "dog", "age": 4},
            {"name": "Luna", "species": "dragon", "age": -3, "extra": "dropped"},
        ]
    )
    llm = LLMGenerator("fake/model", FakerGenerator(seed=1), completion=completion)
    first, second = llm.generate_records("pets", PET, 2)

    assert first == {"name": "Biscuit", "species": "dog", "age": 4}
    assert second["name"] == "Luna"
    assert second["species"] in {"dog", "cat"} and second["age"] >= 0
    assert "extra" not in second
    prompt = completion.calls[0]["messages"][1]["content"]
    assert "pets" in prompt and '"enum"' in prompt


def test_missing_records_are_requested_again():
    completion = fake_completion([{"name": "Only one", "species": "cat", "age": 1}])
    llm = LLMGenerator("fake/model", FakerGenerator(seed=1), completion=completion)
    assert len(llm.generate_records("pets", PET, 3)) == 3
    assert len(completion.calls) == 3


def test_provider_errors_become_generation_errors():
    def broken(**kwargs):
        raise RuntimeError("rate limited")

    llm = LLMGenerator("fake/model", FakerGenerator(seed=1), completion=broken)
    with pytest.raises(GenerationError, match="rate limited"):
        llm.generate_records("pets", PET, 1)


def test_seed_falls_back_to_faker_when_llm_fails():
    api = build_model(resolve_refs(load_spec(PETSTORE)))

    def broken(**kwargs):
        raise RuntimeError("offline")

    config = MockConfig(count=3, use_ai=True, model="fake/model")
    llm = LLMGenerator("fake/model", FakerGenerator(seed=1), completion=broken)
    seed = build_seed(api, config, llm=llm)
    assert len(seed["/pets"]) == 3


def test_ai_data_is_cached(tmp_path, monkeypatch):
    spec = resolve_refs(load_spec(PETSTORE))
    api = build_model(spec)
    config = MockConfig(count=2, use_ai=True, model="fake/model", cache_dir=tmp_path)
    completion = fake_completion(
        [
            {"name": "Biscuit", "species": "dog"},
            {"name": "Luna", "species": "cat"},
        ]
    )
    original = LLMGenerator.__init__

    def patched(self, *args, **kwargs):
        original(self, *args, **kwargs, completion=completion)

    monkeypatch.setattr(LLMGenerator, "__init__", patched)

    first = load_or_build_seed(api, spec, config)
    calls_after_first = len(completion.calls)
    second = load_or_build_seed(api, spec, config)
    assert first == second
    assert len(completion.calls) == calls_after_first  # served from cache
    assert list(tmp_path.glob("seed-*.json"))

    load_or_build_seed(api, spec, MockConfig(**{**config.__dict__, "refresh": True}))
    assert len(completion.calls) > calls_after_first


def test_ai_requires_model():
    with pytest.raises(ValueError, match="model"):
        MockConfig(use_ai=True)
