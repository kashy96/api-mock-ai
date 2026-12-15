# How it works

```text
openapi.yaml
     |
     v
+-------------+   +---------------------+   +-----------------+
| Spec loader |-->| Resource detection  |-->| Seed generator  |
| YAML / JSON |   | collections, items, |   | Faker or LLM,   |
| $ref resolve|   | parents, id fields  |   | linked + cached |
+-------------+   +---------------------+   +--------+--------+
                                                     v
                         +-----------------------------------------------+
                         | FastAPI server                                |
                         | routing -> validation -> store (CRUD) -> shape|
                         | + CORS, chaos middleware, admin API, docs     |
                         +-----------------------------------------------+
```

## 1. Loading the spec (`spec/loader.py`)

The document is read from a file or URL, parsed as JSON or YAML, and checked for an
`openapi: 3.x` version and at least one path. Every local `$ref` is then replaced by its
target, so the rest of the code works with plain nested dictionaries.

Circular references (a `Category` with `children: [Category]`) are cut where they repeat
and replaced with a plain object schema. This keeps the tree finite without losing
anything that a mock response realistically needs.

## 2. Resource detection (`spec/model.py`) { #resource-detection }

A **resource** is what makes the mock stateful. Detection is purely structural:

1. A path whose last segment is a parameter (`/pets/{petId}`) is an **item path**; the path
   without it (`/pets`) is a **collection**.
2. Any other path with a static last segment is a collection *candidate*.
3. A candidate becomes a resource if a record schema can be found, in this order: the item
   `GET` response; the array items of the collection `GET` response (also inside envelopes
   like `{"data": [...]}`); the `POST` response or request body.
4. If a parameter segment comes before the collection (`/users/{userId}/orders`), and
   `/users` is a resource, it becomes the **parent**.

Then each operation is classified as `list`, `create`, `read`, `update`, `delete`, or
`custom`. Operations are sorted so that static paths match before parameterized ones
(`/users/me` before `/users/{userId}`).

**Design choice: no configuration.** A config file mapping routes to resources would be more
precise, but most specs follow REST conventions, and needing no setup at all is what makes
the tool fast to adopt. `api-mock-ai validate` shows the result so surprises are easy to
spot.

**Why an envelope array only counts next to pagination fields:** an object like
`{"topProducts": [...]}` (a dashboard) is not a paginated list. Only well-known array names
(`data`, `items`, `results`, ...) or a single array next to fields such as `total` or `page`
are treated as lists.

## 3. Generating seed data (`generate/`)

Resources are generated parents first, so children can be attached to existing parents.

**Faker generator.** A value comes from schema constraints first, then the field name, then
the resource name, then the spec's own examples (see
[Mocking behaviour](behaviour.md#generated-data)). Strings with a `pattern` are checked
against it and, if needed, rebuilt from the regular expression by a small generator
(`generate/regex_gen.py`) that walks the pattern with Python's own regex parser. Each object has a
small context, so person fields agree with each other. Recursion depth is limited, and deep
optional fields are skipped, to keep responses readable.

**LLM generator.** See [AI-generated data](ai-generation.md). The key decision is that **the
LLM output is untrusted**: every field is validated and repaired with Faker. That makes AI
mode an *upgrade* that can never make the mock worse than Faker mode.

**Linking.** After generation:

- ids are assigned (integers from 1, or UUIDs)
- child records get their parent's id (`order.userId`)
- foreign-key fields (`categoryId`, nested `items[].productId`) are set to real ids, and a
  product's price is copied into order lines that reference it
- embedded objects whose name matches a resource (`product.category`) become copies of real
  records

**Determinism.** All randomness comes from seeded generators, so the same inputs always
produce the same data. Generated responses of custom routes are seeded from the request
URL, so they are stable too.

**Caching.** Only AI data is cached. Faker data is fast to regenerate, and caching it would
just add a way for it to go stale.

## 4. Serving (`server.py`, `store.py`, `chaos.py`)

One catch-all FastAPI route receives every request and:

1. strips the base path and finds the matching operation (or answers `404`/`405`)
2. parses and validates the body
3. for resources, checks the parent exists, then calls the store
4. shapes the result: filter, search, sort, paginate, and wrap it in the envelope the
   response schema describes

**Why a catch-all instead of one FastAPI route per operation?** OpenAPI path templates allow
parameter names that are not valid Python identifiers (`{user-id}`), and the matching rules
(static before parameter, `HEAD` falls back to `GET`) need to be under our control.
`/openapi.json` still serves the real API, with its `servers` pointed at the mock.

**Documentation page.** `/docs` is a single static HTML file (no CDN, works offline) that
loads `/__mock__/routes`. That payload is built from the parsed spec plus the running
store, so examples are real responses of the mock, and example path parameters are chosen
deepest-resource first so nested ids belong together.

**The store** is an in-memory dictionary of resource key to entries (`data` + `parent`),
guarded by a lock. It keeps a copy of the seed for `reset`, and every read returns a deep
copy so callers can't mutate stored records by accident.

**Middleware order matters.** The chaos middleware sits *inside* the CORS middleware, so even
simulated errors carry CORS headers. Otherwise a browser would report a CORS error instead
of the `503` you wanted to test.

## Testing approach

- Generated records for the example specs are validated against their schemas.
- The server is tested in-process with `TestClient`: CRUD, nesting, cascades, envelopes,
  validation, chaos and CORS.
- AI generation is tested with a fake completion function, covering repair, retries,
  fallback and caching, without network access or API keys.
- CI runs the suite on Linux and Windows for Python 3.10 to 3.13.
