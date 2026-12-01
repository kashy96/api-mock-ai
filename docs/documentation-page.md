# The documentation page

Every mock serves interactive API documentation at **`/docs`**. It replaces Swagger UI with
a page built for mocks:

![The documentation page](images/docs-page.jpg)

## What it shows

- **Overview:** title, description (Markdown), base URL, the data pack in use, stored record
  counts per resource, authentication schemes, and a **Reset data** button.
- **Endpoints grouped by tag**, in spec order. Untagged endpoints are grouped by their
  first path segment.
- For each endpoint:
    - what the mock does with it ("Stateful: lists stored accounts", "Generated from the
      response schema")
    - required authentication
    - parameters with types, enums and descriptions
    - request and response schemas as an expandable tree, with required, read-only,
      constraints and enum values. Read-only fields are hidden in request bodies.
    - every documented status code
    - a **live example** taken from the running mock
- **Schemas:** every model in `components.schemas`.

## Try it

Each endpoint has a request console:

- Path parameters are pre-filled with ids that exist, so the first click returns data.
  Nested ids are consistent: the example `accountId` owns the example `transactionId`.
- Request bodies are pre-filled with valid examples whose ids point at real records.
- **Simulate** adds `X-Mock-Delay` or `X-Mock-Status` to test slow responses and errors.
- **Copy cURL** gives the same request for a terminal.
- The response shows status, time, size, a highlighted body and headers.
- After a write request, the record counts in the overview update.

## Other features

- Search endpoints with the box at the top (press `/` to focus).
- Deep links: `/docs#get-accounts-accountid` opens that endpoint.
- Light and dark mode (follows the system, with a toggle that is remembered).
- Works on phones, with the endpoint list behind the menu button.
- Fully offline: one HTML file with no CDN or external fonts.

## Raw spec

The original OpenAPI document, with `servers` pointed at the mock, is available at
`/openapi.json` for code generators and other tools. If your API itself uses `/docs` or
`/openapi.json`, both move to `/__mock__/docs` and `/__mock__/openapi.json`.
