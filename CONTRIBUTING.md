# Contributing

Thanks for helping improve api-mock-ai! Bug reports, specs that don't mock well, docs fixes
and features are all welcome.

## Reporting a problem

Open an issue with:

- the command you ran and the full output
- a minimal OpenAPI snippet that shows the problem (remove anything private)
- what you expected to happen

## Setting up

```bash
git clone https://github.com/kashy96/api-mock-ai
cd api-mock-ai
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev,ai,docs]"
```

## Before opening a pull request

```bash
pytest --cov                     # all tests must pass
ruff check . && ruff format .    # lint and format
mkdocs serve                     # if you changed the docs
```

- Add tests for new behaviour. Tests never call a real LLM: use the fake `completion`
  function shown in `tests/test_llm.py`.
- Keep the CLI output ASCII-only, since Windows consoles may not render other characters.
- Add a line to `CHANGELOG.md` under **Unreleased**.

## Project layout

```text
src/api_mock_ai/
  cli.py              Typer CLI (serve, generate, validate)
  config.py           MockConfig options
  server.py           FastAPI app, routing, list shaping, admin API
  docs.py             data for the /docs page (live examples, sample ids)
  static/docs.html    the documentation page (single offline HTML file)
  store.py            in-memory stateful storage
  chaos.py            latency and error simulation middleware
  validation.py       OpenAPI -> JSON Schema validation
  spec/loader.py      loading specs and resolving $refs
  spec/model.py       routes, resources and their relations
  spec/schema.py      schema helpers (allOf/oneOf flattening)
  generate/           seed data: Faker, LLM, cache, linking
  generate/locales.py country packs, regions, aliases, banks
tests/                pytest suite
examples/             example specs used by tests and docs
docs/                 MkDocs documentation
```

## Releasing (maintainers)

See [RELEASING.md](RELEASING.md) for the full step-by-step guide and checklist. In short:

1. Update `__version__` in `src/api_mock_ai/__init__.py` and `CHANGELOG.md`.
2. Commit and push, and wait for CI to pass.
3. Publish a GitHub release with tag `vX.Y.Z`; the `publish` workflow uploads it to PyPI.
