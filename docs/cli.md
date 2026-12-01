# CLI reference

```text
api-mock-ai [--version] COMMAND [ARGS]
```

`SPEC` is always a path or an `http(s)` URL of an OpenAPI 3.0 or 3.1 document, in YAML or
JSON. `python -m api_mock_ai` works the same as `api-mock-ai`.

## `serve`

Start a mock server.

```bash
api-mock-ai serve SPEC [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--host` | `127.0.0.1` | interface to bind; use `0.0.0.0` inside Docker or to share on a LAN |
| `--port`, `-p` | `8000` | port |
| `--count`, `-n` | `10` | records generated per resource |
| `--seed` | `42` | random seed; the same seed gives the same data |
| `--locale`, `-l` | `en_US` | country (`pk`, `in`, `us`, `uk`, `de`...), region (`eu`, `south_asia`) or Faker locale |
| `--ai` | off | generate data with an LLM |
| `--model`, `-m` | `$API_MOCK_AI_MODEL` | LiteLLM model, required with `--ai` |
| `--latency` | `0` | delay per response in ms: `300` or a range `100-500` |
| `--error-rate` | `0` | probability (0-1) of a simulated 500/502/503 |
| `--cors / --no-cors` | `--cors` | send CORS headers allowing any origin |
| `--validate / --no-validate` | `--validate` | validate request bodies |
| `--base-path` | from `servers[0].url` | route prefix; `/` for none |
| `--cache-dir` | `.api-mock-ai` | where AI data is cached |
| `--refresh` | off | ignore the AI cache and regenerate |

## `generate`

Generate data without starting a server. Prints JSON, or writes it with `--output`.

```bash
api-mock-ai generate SPEC [-o FILE] [-n COUNT] [--seed N] [--locale L] [--ai -m MODEL]
```

Output maps resource names to records:

```json
{
  "users": [{ "id": "...", "firstName": "Ayesha", ... }],
  "orders": [{ "id": 1, "userId": "...", ... }]
}
```

If two resources share a name (for example `/orders` and `/users/{id}/orders`), their full
paths are used as keys instead.

## `validate`

Check a spec and print how every route will be mocked, plus the detected resources.
Exits with code 1 if the spec can't be used.

```bash
api-mock-ai validate SPEC
```

## Environment variables

| Variable | Purpose |
|---|---|
| `API_MOCK_AI_MODEL` | default for `--model` |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, ... | provider keys, read by LiteLLM |
