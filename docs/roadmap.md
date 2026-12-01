# Limitations and roadmap

## Current limitations

| Limitation | Workaround |
|---|---|
| Swagger 2.0 is not supported | convert with [converter.swagger.io](https://converter.swagger.io) |
| `$ref`s to other files are not resolved | bundle the spec first, e.g. `redocly bundle` |
| string `pattern` is not used for generation | add an `enum`, `format` or a descriptive field name |
| data is kept in memory only | use `--seed` for repeatable data, or `generate -o` to export it |
| non-JSON bodies are not validated | they are accepted as-is |
| resource detection is convention-based | check `api-mock-ai validate` output |
| authentication is documented but not enforced | any token, or none, is accepted |

## Roadmap

### Next: 0.2

Small, high-value improvements to the core.

- [ ] **Spec examples as hints:** use `example` / `examples` values to guide generated data
- [ ] **`pattern` support:** generate strings that match a regular expression
  (`^[A-Z]{3}-\d{4}$` -> `KHI-2041`)
- [ ] **External `$ref`s:** resolve references to other files and URLs
- [ ] **`--watch`:** reload automatically when the spec file changes
- [ ] **`--persist data.json`:** keep created and changed records between restarts
- [ ] **More country packs:** Bangladesh, UAE, Saudi Arabia, Turkey, Egypt, Nigeria, Brazil,
  Indonesia
- [ ] **Swagger 2.0:** convert automatically on load

### Later: 0.3 and beyond

Bigger features that make the mock behave more like a real backend.

- [ ] **Authentication simulation:** `--auth` returns `401` without a token, `/login`-style
  routes issue tokens the mock then accepts, and `403` for wrong roles
- [ ] **Scenarios:** named states such as `--scenario empty`, `--scenario errors` and
  `--scenario slow-network`, switchable from the docs page
- [ ] **Partial mocking (proxy mode):** forward the routes that already exist on a real
  backend and mock only the missing ones
- [ ] **Record and replay:** record traffic from a real API and serve it back as mock data
- [ ] **Rate-limit simulation:** realistic `429` responses with `Retry-After` per client
- [ ] **Webhooks and callbacks:** send the requests described in `callbacks` / `webhooks`
- [ ] **Business rules:** simple per-resource rules in a config file, for example "a transfer
  reduces the account balance" or "cancelled orders can't be shipped"
- [ ] **Domain packs:** healthcare (FHIR-style patients and encounters), education
  (students, courses, grades), logistics (shipments, tracking events)

### Documentation page

- [ ] Code samples per endpoint (cURL, JavaScript `fetch`, Python `requests`)
- [ ] Export as a Postman / Bruno collection
- [ ] Switch locale and seed from the page without restarting
- [ ] A history of sent requests in the "Try it" panel

### Ecosystem

- [ ] **Official GitHub Action:** `uses: kashy96/api-mock-ai@v1` to start a mock in CI
- [ ] **Docker image on GitHub Container Registry:** `docker run ghcr.io/kashy96/api-mock-ai`
- [ ] **npm wrapper:** `npx api-mock-ai` for frontend developers without Python
- [ ] **VS Code extension:** start a mock for the open spec with one click
- [ ] **pytest plugin:** an `api_mock` fixture configured from `pyproject.toml`

### Research

- [ ] **Realism benchmark:** measure schema validity, format correctness, relational
  consistency and human-rated realism of generated data, and compare api-mock-ai with
  other mock servers and with Faker-only and LLM-only generation
- [ ] **LLM cost/quality study:** compare small local models with hosted models for mock
  data: realism vs. latency vs. cost, and how much schema-guided repair helps
- [ ] **Write-up:** publish the results as a blog post or a short paper

Have an idea, or want to work on one of these? Open an issue or a pull request.
