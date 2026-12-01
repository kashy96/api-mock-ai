# Python API

## `create_app`

```python
from api_mock_ai import create_app

app = create_app(spec, config=None, *, seed_data=None)
```

| Argument | Type | Description |
|---|---|---|
| `spec` | `str`, `Path` or `dict` | path or URL of the spec, or an already parsed document |
| `config` | `MockConfig` | options; defaults to `MockConfig()` |
| `seed_data` | `dict` | pre-generated data, skipping generation |

Returns a `fastapi.FastAPI` instance. Useful attributes:

| Attribute | Description |
|---|---|
| `app.state.api` | the parsed `ApiModel` (operations, resources, base path) |
| `app.state.store` | the `Store` holding all records |
| `app.state.config` | the `MockConfig` in use |

Raises `api_mock_ai.errors.SpecError` if the spec can't be used.

## `MockConfig`

```python
from api_mock_ai import MockConfig

config = MockConfig(
    count=10,                # records per resource
    seed=42,                 # same seed, same data
    locale="en_US",          # Faker locale
    use_ai=False,            # generate with an LLM
    model=None,              # LiteLLM model, required when use_ai=True
    latency_ms=(0, 0),       # (min, max) delay per response
    error_rate=0.0,          # 0..1 share of simulated 5xx errors
    cors=True,
    validate_requests=True,
    cache_dir=".api-mock-ai",
    refresh=False,
    base_path=None,          # None = from the spec's servers
)
```

Invalid combinations (negative count, `error_rate` outside 0-1, `use_ai` without a model)
raise `ValueError`.

## Lower-level building blocks

These are stable enough to use, for example to generate fixtures in your own scripts:

```python
from api_mock_ai.spec import load_spec, resolve_refs, build_model
from api_mock_ai.generate import build_seed
from api_mock_ai.generate.faker_gen import FakerGenerator

spec = resolve_refs(load_spec("openapi.yaml"))
api = build_model(spec)
data = build_seed(api, MockConfig(count=100))

gen = FakerGenerator(locale="de_DE", seed=1)
gen.generate({"type": "object", "properties": {"email": {"type": "string"}}}, hint="users")
```

## Errors

| Exception | Raised when |
|---|---|
| `api_mock_ai.errors.ApiMockError` | base class |
| `api_mock_ai.errors.SpecError` | the spec is missing, invalid or unsupported |
| `api_mock_ai.errors.GenerationError` | data generation failed (e.g. unknown locale) |
