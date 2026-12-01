# AI-generated data

Faker picks values field by field. An LLM can write records that make sense *as a whole*:
a product description that matches the product name, a review whose text matches its
rating, a job title that fits the bio.

## Setup

```bash
pip install "api-mock-ai[ai]"
```

api-mock-ai uses [LiteLLM](https://docs.litellm.ai/docs/providers), so any provider it
supports works. Pass the model with `--model` or the `API_MOCK_AI_MODEL` environment variable.

=== "Ollama (local, free)"

    ```bash
    ollama pull llama3.1
    api-mock-ai serve openapi.yaml --ai --model ollama/llama3.1
    ```

=== "Anthropic"

    ```bash
    export ANTHROPIC_API_KEY=...
    api-mock-ai serve openapi.yaml --ai --model anthropic/claude-haiku-5-5
    ```

=== "OpenAI"

    ```bash
    export OPENAI_API_KEY=...
    api-mock-ai serve openapi.yaml --ai --model openai/<model-name>
    ```

=== "Google Gemini"

    ```bash
    export GEMINI_API_KEY=...
    api-mock-ai serve openapi.yaml --ai --model gemini/<model-name>
    ```

A small, fast model is usually enough: the task is structured and every value is checked.

## What happens

1. At startup, for each resource, the model receives the record schema (without noise like
   `xml` or `externalDocs`), the locale, and rules (no placeholders, no real private data,
   leave out the id).
2. Records are requested in batches of 15. Later batches are told which names were already
   used, to avoid duplicates.
3. The reply is parsed leniently: code fences, surrounding prose and `{"records": [...]}`
   wrappers are handled.
4. **Every field is validated against its schema.** Valid values are kept; missing or
   invalid ones are replaced with Faker values; unknown fields are dropped.
5. Ids, parent links and foreign keys are assigned exactly as in Faker mode.
6. The result is cached in `.api-mock-ai/seed-<hash>.json`.

If a request to the model fails (no network, rate limit, bad key), that resource falls back
to Faker and a warning is logged. The server always starts.

## Caching

The cache key covers the spec, model, `--count`, `--seed` and `--locale`. Changing any of
them generates new data; restarting with the same settings is instant and costs nothing.

```bash
api-mock-ai serve openapi.yaml --ai -m ollama/llama3.1 --refresh       # regenerate
api-mock-ai serve openapi.yaml --ai -m ollama/llama3.1 --cache-dir /tmp/mocks
```

You can commit the cache file to share the exact same AI data with your team, or export it
with `api-mock-ai generate ... -o data.json`.

## Privacy

Only the **schema** is sent to the model, never real data. With Ollama, nothing leaves your
machine.
