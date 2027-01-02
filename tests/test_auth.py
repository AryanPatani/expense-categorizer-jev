"""Auth: stored endpoints need X-API-Key; demo and health stay public.

The dummy key is hard-coded on purpose: it is not a secret, it only proves
the plumbing compares values.
"""
from fastapi.testclient import TestClient

from expense_categorizer.api.main import create_app
from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.repository import InMemoryExpenseRepository

KEY = "test-key-123"
DENIED = {"detail": "Invalid or missing API key."}


def _app(api_key=KEY):
    # High lockout ceiling: the 8-request sweep below must see pure 401s.
    # The lockout itself is covered in test_ratelimit.py with small limits.
    return create_app(
        settings=Settings(api_key=api_key, rate_authfail_per_min=100),
        categorizer=FakeCategorizer(),
        repo=InMemoryExpenseRepository(),
    )


def test_missing_key_is_401():
    resp = TestClient(_app()).post("/expenses", json={"label": "uber trip"})
    assert resp.status_code == 401
    assert resp.json() == DENIED


def test_wrong_key_is_identical_401():
    resp = TestClient(_app(), headers={"X-API-Key": "nope"}).post(
        "/expenses", json={"label": "uber trip"})
    assert resp.status_code == 401
    assert resp.json() == DENIED


def test_unconfigured_server_key_denies():
    client = TestClient(_app(api_key=None), headers={"X-API-Key": KEY})
    assert client.post("/expenses", json={"label": "uber trip"}).status_code == 401


def test_non_ascii_key_is_401_not_500():
    # Bytes: httpx rejects a non-ASCII str header client-side, so the request
    # would never reach the app. Raw UTF-8 bytes do reach it.
    client = TestClient(_app(), headers={"X-API-Key": "tëst-kéy-ünïcödé".encode("utf-8")})
    assert client.post("/expenses", json={"label": "uber trip"}).status_code == 401


def test_every_stored_route_needs_a_key():
    app = _app()
    client = TestClient(app)
    calls = [
        (method, path)
        for path, methods in app.openapi()["paths"].items()
        if path.startswith("/expenses") or path.startswith("/reports")
        for method in methods
    ]
    assert len(calls) == 8  # 5 expenses + 3 reports; a new route fails loudly here
    for method, path in calls:
        url = path.replace("{expense_id}", "1")
        kwargs = {}
        if method == "post" and path == "/expenses":
            kwargs["json"] = {"label": "x"}
        elif method == "patch":
            kwargs["json"] = {"corrected_category": "food"}
        elif path == "/expenses/batch":
            kwargs["files"] = {"file": ("b.csv", "description\nx\n", "text/csv")}
        assert client.request(method, url, **kwargs).status_code == 401, (method, path)


def test_demo_and_health_stay_public():
    client = TestClient(_app())
    assert client.get("/health").status_code == 200
    assert client.post("/demo/categorize", json={"label": "x"}).status_code == 200
