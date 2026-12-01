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

## Roadmap

- [ ] Resolve external `$ref`s (other files and URLs)
- [ ] Use `example`/`examples` from the spec as hints for realistic values
- [ ] Generate strings that match `pattern`
- [ ] Persist the store to a JSON file between restarts (`--persist`)
- [ ] Optional authentication simulation (`401` without a bearer token)
- [ ] Webhook / callback simulation
- [ ] Official GitHub Action
- [ ] Benchmark: realism and schema validity compared with other mock servers

Have an idea? Open an issue.
