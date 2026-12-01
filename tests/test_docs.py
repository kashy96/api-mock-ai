from __future__ import annotations

from fastapi.testclient import TestClient

from api_mock_ai import MockConfig, create_app
from tests.conftest import EXAMPLES, json_response, minimal_spec

BANKING = EXAMPLES / "banking.yaml"


def banking() -> TestClient:
    return TestClient(create_app(BANKING, MockConfig(count=5, locale="pk")))


def test_docs_page_is_served_without_swagger():
    client = banking()
    page = client.get("/docs")
    assert page.status_code == 200
    assert "Nova Digital Bank API" in page.text and "/__mock__/routes" in page.text
    assert "swagger-ui" not in page.text.lower()


def test_routes_payload():
    data = banking().get("/__mock__/routes").json()
    assert data["title"] == "Nova Digital Bank API"
    assert data["data"]["localeDescription"].startswith("Pakistan")
    assert [t["name"] for t in data["tags"]][:2] == ["Auth", "Customers"]
    login = next(op for op in data["operations"] if op["path"] == "/auth/login")
    assert login["kind"] == "custom" and login["security"] == []
    statement = next(
        op
        for op in data["operations"]
        if op["method"] == "GET" and op["path"] == "/accounts/{accountId}/transactions"
    )
    assert statement["security"] == ["bearerAuth"]
    assert statement["example"]["status"] == 200


def test_every_example_url_resolves():
    client = banking()
    for op in client.get("/__mock__/routes").json()["operations"]:
        if op["method"] != "GET":
            continue
        url = op["fullPath"]
        for param in op["parameters"]:
            if param["in"] == "path":
                url = url.replace("{" + param["name"] + "}", str(param["example"]))
        assert client.get(url).status_code == 200, url


def test_request_examples_are_valid_and_linked():
    client = banking()
    data = client.get("/__mock__/routes").json()
    transfer = next(
        op
        for op in data["operations"]
        if op["method"] == "POST" and op["path"] == "/accounts/{accountId}/transactions"
    )
    body = transfer["requestBody"]["example"]
    beneficiaries = {b["id"] for b in client.get("/v1/beneficiaries").json()}
    assert body["beneficiaryId"] in beneficiaries
    account = transfer["parameters"][0]["example"]
    created = client.post(f"/v1/accounts/{account}/transactions", json=body)
    assert created.status_code == 201


def test_server_fills_fields_the_request_cannot_set():
    client = banking()
    account = client.get("/v1/accounts").json()[0]["id"]
    created = client.post(
        f"/v1/accounts/{account}/transactions", json={"amount": 500, "beneficiaryId": 1}
    ).json()
    assert created["accountId"] == account
    assert created["currency"] == "PKR" and created["reference"].startswith("TXN")
    assert created["status"] in {"completed", "pending", "failed", "reversed"}


def test_docs_move_when_the_api_uses_docs_path():
    spec = minimal_spec({"/docs": {"get": {"responses": json_response({"type": "object"})}}})
    client = TestClient(create_app(spec))
    assert client.get("/__mock__/docs").status_code == 200
    assert client.get("/__mock__/openapi.json").status_code == 200
