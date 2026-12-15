# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-15

### Added

- `pattern` support: strings always match their schema `pattern`. A realistic value that
  already matches is kept; otherwise one is generated from the regular expression,
  respecting `minLength` and `maxLength`.
- Spec examples as hints: `example` and `examples` guide fields that the field-name rules
  can't place. A list of examples is used as a set of choices, a code-like example
  (`INV-2041`) keeps its shape with new letters and digits, a text example is used as is,
  and numeric examples set the range of generated numbers.

## [0.1.1] - 2026-12-08

### Fixed

- Birth dates (`dateOfBirth`, `birth_date`, `dob`, `birthday`) are now those of adults aged
  18 to 80 instead of recent dates.

### Changed

- The CLI starts about three times faster: FastAPI and Faker are loaded only by the
  commands that need them.

## [0.1.0] - 2026-12-01

### Added

- `api-mock-ai serve`, `generate` and `validate` commands.
- OpenAPI 3.0 and 3.1 support (YAML/JSON, local files and URLs) with local `$ref` resolution,
  including circular references.
- Automatic detection of REST resources, nested resources and id fields.
- Stateful in-memory CRUD with cascade delete and `POST /__mock__/reset`.
- Realistic Faker data based on formats, field names and the resource being generated,
  with consistent people per object.
- Relations: nested resources, foreign keys (also nested), embedded objects.
- Optional LLM generation through LiteLLM with schema validation, Faker repair, fallback
  and disk caching.
- Filtering, search, sorting and pagination, including envelope responses.
- Request body validation with readable `422` errors.
- Latency and error simulation (`--latency`, `--error-rate`, `X-Mock-Delay`, `X-Mock-Status`).
- Interactive documentation page at `/docs` (replaces Swagger UI): endpoints by tag,
  schema trees, live examples, "Try it" console with error simulation and cURL export,
  search, deep links, dark mode, mobile layout, offline.
- Country packs and regions for `--locale`: `pk`, `in`, `us`, `uk`, euro-area countries,
  `eu` and `south_asia`, with local phones, cities, currency, price scale and banks.
- Banking data: bank names, IBAN with valid check digits, BIC, IFSC, account numbers,
  routing numbers, sort codes, cards, PAN/CNIC/UPI, transactions with matching narrations.
- `examples/banking.yaml`, a retail banking API.
- Server-side fields on create (fields the request can't contain), order totals computed
  from line items, several children per parent for nested resources.
- CORS enabled by default; clear error when the port is already in use.
- Python API: `create_app()` and `MockConfig`.
