# api-mock-ai

**Realistic, stateful mock APIs from any OpenAPI spec, powered by Faker or LLMs.**

```bash
pip install api-mock-ai
api-mock-ai serve openapi.yaml
```

## Why

When a frontend team waits for a backend, a mock server built from the OpenAPI spec lets
both sides work in parallel. Most mock servers, however:

- return placeholder values (`"name": "string"`, `"email": "abc123"`), which make UIs look
  broken and hide layout problems
- forget everything: a `POST` succeeds, but the next `GET` doesn't show the new record
- ignore relations: `/users/5/orders` returns orders for random users

`api-mock-ai` fixes all three, with no configuration beyond the spec you already have.

## Highlights

- **Realistic data** from field names, formats and context, consistent within each object
- **Follows your spec**: strings match their `pattern`, and `example` values guide the data
- **Stateful CRUD** with nested resources and cascade deletes
- **Consistent relations**: foreign keys and embedded objects point at real records
- **LLM generation** (optional), validated against the schema and cached
- **Lists that behave like real APIs**: pagination, envelopes, filtering, sorting, search
- **Request validation** with readable `422` errors
- **Chaos testing**: latency and error injection, globally or per request
- **Country and banking data**: `--locale pk`, `in`, `eu`... with local phones, currency,
  banks, IBAN/BIC/IFSC
- **Interactive documentation** at `/docs` with live examples and a "Try it" console

## Next steps

- [Getting started](getting-started.md): run your first mock in a minute
- [Mocking behaviour](behaviour.md): exactly what each request does
- [How it works](how-it-works.md): the architecture and design decisions
