# Mocking behaviour

This page describes exactly what the mock does with each kind of request.

## Route kinds

Every operation in the spec gets one of these behaviours (shown by `api-mock-ai validate`):

| Kind | Typical route | Behaviour |
|---|---|---|
| `list` | `GET /pets` | records from the store, filtered, sorted, paginated |
| `create` | `POST /pets` | validate, assign id, fill server fields, store, `201` |
| `read` | `GET /pets/{petId}` | the record or `404` |
| `update` | `PUT`/`PATCH /pets/{petId}` | replace or merge, or `404` |
| `delete` | `DELETE /pets/{petId}` | remove with children, `204` or `404` |
| `generated` | `GET /stats`, `POST /login` | a response generated from the response schema |

## Generated data

Each value is chosen by looking at, in order:

1. **Hard constraints**: `enum`, `const`, `pattern`, `format`, `minimum`/`maximum`,
   `minLength`/`maxLength`, `minItems`/`maxItems`, `uniqueItems`.
2. **The field name**: `email`, `phone`, `city`, `price`, `createdAt`, `avatarUrl`,
   `status`, `description`, and many more.
3. **The resource**: `name` means a person's name on `users`, a product name on `products`,
   a pet name on `pets`, a category name on `categories`, a company on `companies`.
4. **The spec's own examples**, when nothing above applies (see below).

### Patterns

A string with a `pattern` always matches it. If the realistic value already matches (an
email for `pattern: "@"`), it is kept; otherwise a new value is built from the regular
expression itself, within `minLength`/`maxLength`:

| Schema | Generated |
|---|---|
| `pattern: "^[A-Z]{3}-\\d{4}$"` | `KHI-2041`, `SZY-4177` |
| `pattern: "^\\+92 3\\d{2} \\d{7}$"` | `+92 350 0806360` |
| `pattern: "^PK\\d{2}[A-Z]{4}\\d{16}$"` | `PK90HXZM2585178128657070` |

Character classes, groups, alternation and repetition are supported. Patterns that need
lookarounds or backreferences can't be generated this way; those fields keep their normal
value.

### Examples as hints

`example` (OpenAPI 3.0) and `examples` (OpenAPI 3.1 / JSON Schema) guide fields that the
rules above can't place:

| Schema | Generated |
|---|---|
| `examples: [draft, sent, paid]` | one of `draft`, `sent`, `paid` |
| `example: INV-2041` | `HSR-3597`, `USC-1748`: same shape, new letters and digits |
| `example: "Leave at the back door"` | the example itself |
| `type: integer, example: 40` | numbers around 40 (20 to 60) |
| `type: number, examples: [1.5, 4.5]` | numbers between 1.5 and 4.5 |

Bounds still win: `example: 1000` with `maximum: 10` gives values up to 10.

Inside one object, `firstName`, `lastName`, `fullName`, `username` and `email` describe the
same person.

### Locales

`--locale` accepts a country (`pk`, `in`, `us`, `uk`...), a region (`eu`) or any
[Faker locale](https://faker.readthedocs.io/en/master/locales.html). Country packs add
phone formats, currency, price levels and banks; see
[Countries, regions and banking data](data-packs.md). Free text always uses English words,
because many locales only have Latin placeholder text.

### Determinism

Data depends only on the spec, `--seed`, `--count` and `--locale`. Restarting the server
gives the same records, which keeps screenshots and tests stable. The one exception is
dates: they are generated relative to the start of the current day (UTC), so they stay
recent. Records are identical within a day and differ only in their dates across days. Generated (non-resource)
routes are also stable: the same URL always returns the same body.

## Nested resources

Each parent gets between a quarter and half of `--count` children (2 to 5 by default), so
every account has a statement and every user has orders.

## Ids

- Integer ids count up from 1; new records get `max + 1`.
- String ids are UUIDs.
- The id field is `id`, or the item path parameter (`/items/{sku}` uses `sku`), or
  `<resource>Id` / `<resource>_id`.

## Creating records

`POST` bodies are validated, then stored with:

- a new id
- `createdAt`/`updatedAt` (and similar names) set to now
- other `readOnly` fields generated
- fields the request schema doesn't contain at all generated too (a transfer request has an
  amount and a payee; the stored transaction also gets a status, reference and currency)
- `total`-style fields computed from line items (quantity x unit price)

For nested resources, the parent's id is filled in (`POST /users/5/orders` sets
`order.userId = 5` when the schema has such a field).

## Updating and deleting

- `PATCH` merges the body into the record; nothing is required.
- `PUT` replaces the record but keeps the id and the creation timestamp.
- Both refresh `updatedAt`-style fields.
- `DELETE` also removes nested children: deleting a user deletes the user's orders.

## Lists

### Filtering and search

Any query parameter that matches a field name filters on it (case-insensitive exact match):
`?status=active&role=admin`. Parameters that are not fields (API keys, tracking params) are
ignored. `q`, `search` or `query` search every text field.

### Sorting

`?sort=price`, `?sort=-price`, or `?sort_by=price&order=desc`. `sortBy`, `order_by` and
`orderBy` also work.

### Pagination

| Style | Parameters |
|---|---|
| offset | `limit` + `offset` (or `skip`/`take`, `size`) |
| page | `page` + `per_page` (or `perPage`, `page_size`, `pageSize`); default page size 20 |

### Envelopes

When the list response is an object, api-mock-ai finds the array (`data`, `items`,
`results`, `records`, `content`, `list`, `rows`, or the only array next to pagination
fields) and fills common pagination fields by name, also inside `meta`, `pagination`,
`page_info`/`pageInfo` and `paging` objects:

| Field names | Value |
|---|---|
| `total`, `count`, `totalCount`, `total_items`, ... | number of matching records |
| `page`, `currentPage`, `page_number` | current page |
| `limit`, `per_page`, `pageSize`, `size` | page size |
| `offset`, `skip` | offset |
| `pages`, `total_pages`, `pageCount` | number of pages |
| `hasMore`, `has_next`, `hasNextPage` | whether more records follow |
| `next`, `previous` | query string for the next/previous page, or `null` |

Single-record envelopes like `{"data": {...}}` are supported for reads, and for request
bodies.

## Validation

Request bodies are validated against the spec with JSON Schema (OpenAPI 3.0 quirks such as
`nullable` and boolean `exclusiveMinimum` are handled):

- `readOnly` properties are never required in requests
- `PATCH` bodies are validated without `required`
- invalid JSON gets `400`; schema errors get `422` with a list of problems

Disable with `--no-validate`.

## Errors and edge cases

| Situation | Response |
|---|---|
| unknown path | `404` with a hint to `/docs` |
| known path, wrong method | `405` with an `Allow` header |
| unknown id, or parent not found | `404` (`"Pet not found"`) |
| `HEAD` | same status as `GET`, no body |
| `GET /` (when not in the spec) | an overview of resources and the docs URL |

## Chaos

| Setting | Effect |
|---|---|
| `--latency 300` / `--latency 100-800` | every API response is delayed |
| `--error-rate 0.1` | 10% of requests fail with `500`, `502` or `503` |
| header `X-Mock-Delay: 2000` | delay this request (max 60 s) |
| header `X-Mock-Status: 404` | this request fails with that status (400-599) |

Admin routes, `/docs` and `/openapi.json` are never delayed or failed.

## Admin API

| Endpoint | Purpose |
|---|---|
| `GET /__mock__/health` | health check |
| `GET /__mock__/resources` | resources, id fields, parents, counts |
| `GET /__mock__/data` | every stored record |
| `POST /__mock__/reset` | restore the generated data |

If your spec itself defines `/docs` or `/openapi.json`, the documentation page moves to
`/__mock__/docs`.
