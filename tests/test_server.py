from __future__ import annotations

from fastapi.testclient import TestClient

from api_mock_ai import MockConfig, create_app
from tests.conftest import PETSTORE, json_response, minimal_spec

# ---------------------------------------------------------------------- reading


def test_list_and_read(petstore):
    pets = petstore.get("/v1/pets").json()
    assert len(pets) == 5
    first = petstore.get(f"/v1/pets/{pets[0]['id']}").json()
    assert first == pets[0]


def test_unknown_record_is_404(petstore):
    response = petstore.get("/v1/pets/9999")
    assert response.status_code == 404
    assert response.json()["error"] == "Pet not found"


def test_unknown_route_is_404(petstore):
    response = petstore.get("/v1/nope")
    assert response.status_code == 404
    assert "/v1/nope" in response.json()["error"]


def test_wrong_method_is_405(petstore):
    response = petstore.put("/v1/pets", json={})
    assert response.status_code == 405
    assert "GET" in response.headers["allow"]


def test_head_request(petstore):
    response = petstore.head("/v1/pets")
    assert response.status_code == 200 and response.content == b""


def test_root_lists_resources(petstore):
    body = petstore.get("/").json()
    assert "/v1/pets" in body["resources"]


# ---------------------------------------------------------------------- writing


def test_create_then_read(petstore):
    created = petstore.post("/v1/pets", json={"name": "Rex", "species": "dog"})
    assert created.status_code == 201
    pet = created.json()
    assert pet["id"] == 6 and pet["name"] == "Rex"
    assert "createdAt" in pet  # read-only timestamp filled by the server
    assert petstore.get(f"/v1/pets/{pet['id']}").json() == pet
    assert len(petstore.get("/v1/pets").json()) == 6


def test_patch_merges(petstore):
    before = petstore.get("/v1/pets/1").json()
    after = petstore.patch("/v1/pets/1", json={"name": "Renamed"}).json()
    assert after["name"] == "Renamed" and after["species"] == before["species"]


def test_put_replaces_but_keeps_id(shop):
    user = shop.get("/api/users").json()["data"][0]
    body = {"firstName": "Ayesha", "lastName": "Khan", "email": "ayesha@example.com"}
    updated = shop.put(f"/api/users/{user['id']}", json=body).json()
    assert updated["id"] == user["id"] and updated["createdAt"] == user["createdAt"]
    assert "phone" not in updated  # PUT replaces the record


def test_delete(petstore):
    assert petstore.delete("/v1/pets/2").status_code == 204
    assert petstore.get("/v1/pets/2").status_code == 404
    assert petstore.delete("/v1/pets/2").status_code == 404


def test_validation_errors(petstore):
    response = petstore.post("/v1/pets", json={"name": "Rex", "species": "dragon"})
    assert response.status_code == 422
    assert any("species" in detail for detail in response.json()["details"])
    missing = petstore.post("/v1/pets", json={"name": "Rex"})
    assert missing.status_code == 422


def test_patch_does_not_require_fields(petstore):
    assert petstore.patch("/v1/pets/1", json={"age": 3}).status_code == 200


def test_invalid_json(petstore):
    response = petstore.post(
        "/v1/pets", content=b"{not json", headers={"content-type": "application/json"}
    )
    assert response.status_code == 400


def test_validation_can_be_disabled():
    client = TestClient(create_app(PETSTORE, MockConfig(count=2, validate_requests=False)))
    assert client.post("/v1/pets", json={"anything": True}).status_code == 201


def test_reset(petstore):
    petstore.delete("/v1/pets/1")
    assert petstore.post("/__mock__/reset").json() == {"reset": True}
    assert petstore.get("/v1/pets/1").status_code == 200


# ---------------------------------------------------------------------- lists


def test_filter_and_search(petstore):
    pets = petstore.get("/v1/pets").json()
    species = pets[0]["species"]
    filtered = petstore.get(f"/v1/pets?species={species}").json()
    assert filtered and all(p["species"] == species for p in filtered)
    name = pets[0]["name"]
    assert any(p["name"] == name for p in petstore.get(f"/v1/pets?q={name[:3]}").json())


def test_limit_offset(petstore):
    pets = petstore.get("/v1/pets").json()
    assert petstore.get("/v1/pets?limit=2&offset=1").json() == pets[1:3]


def test_sorting(shop):
    items = shop.get("/api/products?sort=-price").json()["items"]
    prices = [item["price"] for item in items]
    assert prices == sorted(prices, reverse=True)


def test_page_envelope(shop):
    body = shop.get("/api/users?page=2&per_page=3").json()
    assert len(body["data"]) == 3
    assert body["meta"] == {"total": 10, "page": 2, "per_page": 3, "total_pages": 4}


def test_offset_envelope(shop):
    body = shop.get("/api/products?limit=4&offset=8").json()
    assert len(body["items"]) == 2
    assert (body["total"], body["limit"], body["offset"], body["hasMore"]) == (10, 4, 8, False)


def test_item_envelope(shop):
    body = shop.get("/api/products/1").json()
    assert body["data"]["id"] == 1


# ---------------------------------------------------------------------- nesting


def test_nested_resources_belong_to_parent(shop):
    user = shop.get("/api/users").json()["data"][0]
    orders = shop.get(f"/api/users/{user['id']}/orders").json()
    assert orders and all(order["userId"] == user["id"] for order in orders)


def test_nested_create_and_cascade_delete(shop):
    user = shop.post(
        "/api/users", json={"firstName": "Ali", "lastName": "Raza", "email": "ali@example.com"}
    ).json()
    order = shop.post(
        f"/api/users/{user['id']}/orders", json={"items": [{"productId": 1, "quantity": 2}]}
    )
    assert order.status_code == 201 and order.json()["userId"] == user["id"]
    order_id = order.json()["id"]
    assert shop.get(f"/api/users/{user['id']}/orders/{order_id}").status_code == 200

    shop.delete(f"/api/users/{user['id']}")
    assert shop.get(f"/api/users/{user['id']}/orders").status_code == 404
    snapshot = shop.get("/__mock__/data").json()["/users/{userId}/orders"]
    assert all(o["id"] != order_id for o in snapshot)


def test_parent_must_exist(shop):
    assert shop.get("/api/users/missing/orders").status_code == 404


def test_order_of_other_user_is_hidden(shop):
    users = shop.get("/api/users").json()["data"]
    order = shop.get(f"/api/users/{users[0]['id']}/orders").json()[0]
    assert shop.get(f"/api/users/{users[1]['id']}/orders/{order['id']}").status_code == 404


# ---------------------------------------------------------------------- custom routes


def test_custom_route_is_stable(shop):
    first = shop.get("/api/stats/dashboard").json()
    assert first == shop.get("/api/stats/dashboard").json()
    assert 0 <= first["conversionRate"] <= 1


def test_custom_route_reuses_resource_records(shop):
    me = shop.get("/api/users/me").json()
    ids = {user["id"] for user in shop.get("/api/users?per_page=50").json()["data"]}
    assert me["id"] in ids


def test_spec_without_resources():
    spec = minimal_spec(
        {
            "/ping": {
                "get": {
                    "responses": json_response(
                        {"type": "object", "properties": {"pong": {"type": "boolean"}}}
                    )
                }
            }
        }
    )
    client = TestClient(create_app(spec))
    assert isinstance(client.get("/ping").json()["pong"], bool)


# ---------------------------------------------------------------------- extras


def test_chaos_headers(petstore):
    assert petstore.get("/v1/pets", headers={"X-Mock-Status": "503"}).status_code == 503
    assert petstore.get("/v1/pets", headers={"X-Mock-Status": "200"}).status_code == 200


def test_error_rate():
    client = TestClient(create_app(PETSTORE, MockConfig(count=1, error_rate=1.0)))
    assert client.get("/v1/pets").status_code in {500, 502, 503}
    assert client.get("/__mock__/health").status_code == 200  # admin routes are exempt


def test_cors(petstore):
    response = petstore.options(
        "/v1/pets",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    assert response.headers["access-control-allow-origin"] in {"*", "http://localhost:3000"}


def test_docs_show_the_real_spec(petstore):
    spec = petstore.get("/openapi.json").json()
    assert spec["info"]["title"] == "Pet Store"
    assert spec["servers"] == [{"url": "/v1", "description": "api-mock-ai"}]
    assert petstore.get("/docs").status_code == 200


def test_admin_resources(shop):
    resources = {r["name"]: r for r in shop.get("/__mock__/resources").json()}
    assert resources["orders"]["parent"] == "users"
    assert resources["users"]["count"] == 10
