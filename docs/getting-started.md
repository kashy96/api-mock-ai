# Getting started

## Install

```bash
pip install api-mock-ai
```

Python 3.10 or newer is required. For LLM-generated data, install the extra:
`pip install "api-mock-ai[ai]"`.

## Run your first mock

The repository contains two example specs. Start the e-commerce one:

```bash
api-mock-ai serve examples/ecommerce.yaml
```

The banner shows where everything is:

```text
API     http://localhost:8000/api
Docs    http://localhost:8000/docs
Admin   http://localhost:8000/__mock__/resources
```

The `/api` prefix comes from the spec's `servers` entry (`http://localhost:8000/api`).
Use `--base-path /` to serve without a prefix.

## Make some requests

```bash
# a page of users, wrapped in the envelope the spec defines
curl "http://localhost:8000/api/users?page=1&per_page=3"

# the three most expensive products
curl "http://localhost:8000/api/products?sort=-price&limit=3"

# create a user...
curl -X POST http://localhost:8000/api/users \
     -H "Content-Type: application/json" \
     -d '{"firstName": "Ali", "lastName": "Raza", "email": "ali@example.com"}'

# ...and it is there on the next request
curl "http://localhost:8000/api/users?q=raza"
```

Or open `http://localhost:8000/docs` and use **Try it** on any endpoint
(see [the documentation page](documentation-page.md)).

## Use your own spec

```bash
api-mock-ai validate path/to/openapi.yaml   # see how each route will be mocked
api-mock-ai serve path/to/openapi.yaml
api-mock-ai serve https://example.com/openapi.json
```

`validate` prints every route with its behaviour (`list`, `create`, `read`, `update`,
`delete`, or `generated`) and the resources it detected. If a route you expected to be
stateful shows `generated`, see [how resources are detected](how-it-works.md#resource-detection).

## Point your frontend at it

CORS is enabled by default, so a dev server on another port can call the mock directly:

```ts
// .env.development
VITE_API_URL=http://localhost:8000/api
```

## Common options

```bash
api-mock-ai serve openapi.yaml --port 4010          # another port
api-mock-ai serve openapi.yaml -n 50                # 50 records per resource
api-mock-ai serve openapi.yaml --locale pk          # Pakistani names, phones, PKR, banks
api-mock-ai serve openapi.yaml --locale eu          # mixed euro-area countries
api-mock-ai serve openapi.yaml --seed 7             # a different (but repeatable) dataset
api-mock-ai serve openapi.yaml --latency 100-800    # feel like a real network
```

See the full [CLI reference](cli.md).
