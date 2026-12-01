"""Generate seed records with a large language model via LiteLLM.

The LLM is called once per resource when the server starts, never per request.
Its output is untrusted: every field is validated against the schema, and any
missing or invalid value is replaced with a Faker value, so the mock always
serves data that matches the spec even when the model makes mistakes.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from api_mock_ai.errors import GenerationError
from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.generate.locales import describe_locale
from api_mock_ai.validation import is_valid

BATCH_SIZE = 15

SYSTEM_PROMPT = (
    "You generate realistic, diverse mock data for API development and testing. "
    "Reply with a JSON array only: no prose, no markdown fences."
)

PROMPT_TEMPLATE = """\
Generate {count} realistic records for the "{name}" resource of the "{api_title}" API.

Each record must be a JSON object that matches this JSON Schema:
{schema}

Rules:
- Use realistic values for {locale}: names, cities, phone formats, currency, banks.
- Make records varied and consistent with each other (e.g. email matches the person's name).
- Never use placeholders such as "string", "example", "foo" or "lorem ipsum".
- Do not use real people's private data.
- Leave out the "{id_field}" field; ids are assigned automatically.
{avoid}
Return only the JSON array."""


class LLMGenerator:
    """Seed-data generator backed by any model LiteLLM supports."""

    def __init__(
        self,
        model: str,
        faker: FakerGenerator,
        *,
        api_title: str = "API",
        temperature: float = 0.9,
        completion: Callable[..., Any] | None = None,
    ) -> None:
        self.model = model
        self.faker = faker
        self.api_title = api_title
        self.temperature = temperature
        self._completion = completion

    def generate_records(
        self, name: str, schema: dict[str, Any], count: int, id_field: str = "id"
    ) -> list[dict[str, Any]]:
        """Generate ``count`` records for a resource, repaired to match ``schema``."""
        records: list[dict[str, Any]] = []
        while len(records) < count:
            batch_size = min(BATCH_SIZE, count - len(records))
            raw = self._ask(name, schema, batch_size, id_field, records)
            batch = [self.repair(item, schema, name) for item in raw if isinstance(item, dict)]
            if not batch:
                raise GenerationError(f"The model returned no usable records for '{name}'.")
            records.extend(batch[:batch_size])
        return records

    def repair(self, record: dict[str, Any], schema: dict[str, Any], name: str) -> dict[str, Any]:
        """Keep valid LLM values and replace missing/invalid ones with Faker values."""
        properties: dict[str, Any] = schema.get("properties") or {}
        if not properties:
            return record
        fallback = self.faker.generate(schema, hint=name)
        repaired: dict[str, Any] = {}
        for prop, prop_schema in properties.items():
            value = record.get(prop)
            if prop in record and isinstance(prop_schema, dict) and is_valid(value, prop_schema):
                repaired[prop] = value
            elif prop in fallback:
                repaired[prop] = fallback[prop]
        return repaired

    # ------------------------------------------------------------------ internals

    def _ask(
        self,
        name: str,
        schema: dict[str, Any],
        count: int,
        id_field: str,
        existing: list[dict[str, Any]],
    ) -> list[Any]:
        avoid = ""
        if existing:
            samples = [r.get("name") or r.get("title") or r.get("email") for r in existing]
            samples = [str(s) for s in samples if s][:20]
            if samples:
                avoid = f"- Do not repeat these values: {', '.join(samples)}\n"
        prompt = PROMPT_TEMPLATE.format(
            count=count,
            name=name,
            api_title=self.api_title,
            schema=json.dumps(_prompt_schema(schema), indent=1),
            locale=describe_locale(self.faker.locale),
            id_field=id_field,
            avoid=avoid,
        )
        try:
            response = self._complete(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=self.temperature,
            )
            text = response.choices[0].message.content or ""
        except GenerationError:
            raise
        except Exception as exc:  # LiteLLM raises many provider-specific errors
            raise GenerationError(f"LLM request failed for '{name}': {exc}") from exc
        return extract_json_array(text)

    def _complete(self, **kwargs: Any) -> Any:
        if self._completion is None:
            try:
                import litellm
            except ImportError as exc:
                raise GenerationError(
                    "AI generation needs the optional dependency: pip install 'api-mock-ai[ai]'"
                ) from exc
            litellm.suppress_debug_info = True
            self._completion = litellm.completion
        return self._completion(**kwargs)


def extract_json_array(text: str) -> list[Any]:
    """Parse a JSON array from model output, tolerating code fences and chatter."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    for candidate in (cleaned, _outer_brackets(cleaned)):
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            # Some models wrap the array: {"records": [...]}
            arrays = [value for value in data.values() if isinstance(value, list)]
            if arrays:
                return arrays[0]
            return [data]
    raise GenerationError("The model response did not contain a JSON array.")


def _outer_brackets(text: str) -> str | None:
    start, end = text.find("["), text.rfind("]")
    return text[start : end + 1] if 0 <= start < end else None


def _prompt_schema(schema: Any, depth: int = 0) -> Any:
    """Shrink a schema for the prompt: drop noise and cut very deep nesting."""
    if isinstance(schema, list):
        return [_prompt_schema(item, depth) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if depth > 4:
        return {"type": schema.get("type", "object")}
    keep = {
        key: value
        for key, value in schema.items()
        if key not in {"xml", "externalDocs", "deprecated", "discriminator"}
    }
    return {key: _prompt_schema(value, depth + 1) for key, value in keep.items()}
