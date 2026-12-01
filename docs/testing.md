# Testing and CI

## pytest fixture

`create_app` returns a FastAPI app, so tests can use it in-process, without a network port:

```python
# conftest.py
import pytest
from fastapi.testclient import TestClient
from api_mock_ai import MockConfig, create_app


@pytest.fixture
def api():
    app = create_app("openapi.yaml", MockConfig(count=5, seed=1))
    return TestClient(app)
```

```python
# test_client_library.py
def test_lists_users(api):
    users = api.get("/api/users").json()["data"]
    assert len(users) == 5


def test_handles_server_errors(api):
    response = api.get("/api/users", headers={"X-Mock-Status": "503"})
    assert response.status_code == 503
```

A new app per test gives every test fresh data. To share one app, call
`POST /__mock__/reset` between tests.

## Frontend end-to-end tests

Start the mock before Playwright or Cypress:

```bash
api-mock-ai serve openapi.yaml --port 4010 --seed 1 &
npx playwright test
```

Because data is deterministic, assertions like "the first product is *Eco Water Bottle*"
stay stable as long as the spec and seed don't change.

## GitHub Actions

```yaml
jobs:
  e2e:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install api-mock-ai
      - run: api-mock-ai serve openapi.yaml --port 4010 &
      - run: npm ci && npx playwright test
        env:
          API_URL: http://localhost:4010
```

## Fixtures for other tools

```bash
api-mock-ai generate openapi.yaml -n 100 -o fixtures.json
```

The output maps each resource name to its records, ready for seeding a development database
or loading into Storybook stories.

## Docker Compose

```yaml
services:
  api:
    build: https://github.com/kashy96/api-mock-ai.git
    ports: ["8000:8000"]
    volumes: ["./openapi.yaml:/spec/openapi.yaml:ro"]
  web:
    build: .
    environment:
      API_URL: http://api:8000/api
```
