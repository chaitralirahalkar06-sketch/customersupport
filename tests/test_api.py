"""Tests for the SupportSphere HTTP API."""

import pytest
from fastapi.testclient import TestClient

from backend.database.repository import InMemoryTicketRepository
from backend.main import create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(InMemoryTicketRepository()))


def test_health_and_swagger_docs(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_chat_acknowledges_customer_request(client: TestClient) -> None:
    response = client.post(
        "/api/chat",
        json={"message": "I need help with my order", "customer_name": "Ari"},
    )

    assert response.status_code == 200
    assert "received" in response.json()["reply"].lower()
    assert response.json()["suggested_action"] == "Create a ticket at POST /api/tickets."


@pytest.mark.parametrize(
    "payload",
    [
        {"message": "   "},
        {"message": "help", "unexpected": True},
        {"message": "x" * 5001},
    ],
)
def test_chat_rejects_invalid_requests(client: TestClient, payload: dict[str, object]) -> None:
    response = client.post("/api/chat", json=payload)

    assert response.status_code == 422
    assert all("input" not in error for error in response.json()["detail"])


def test_invalid_ticket_email_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/tickets",
        json={
            "subject": "Login issue",
            "message": "I cannot sign in.",
            "customer_email": "not-an-email",
        },
    )

    assert response.status_code == 422


def test_cors_allows_configured_origin_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORTSPHERE_CORS_ORIGINS", "https://support.example.com")
    client = TestClient(create_app())

    allowed = client.options(
        "/api/tickets",
        headers={
            "Origin": "https://support.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    denied = client.options(
        "/api/tickets",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert allowed.headers["access-control-allow-origin"] == "https://support.example.com"
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize(
    "origin",
    ["*", "https://support.example.com/api", "http://:8080"],
)
def test_unsafe_cors_configuration_is_rejected(
    monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    monkeypatch.setenv("SUPPORTSPHERE_CORS_ORIGINS", origin)

    with pytest.raises(ValueError, match="explicit HTTP"):
        create_app()


def test_unexpected_error_returns_generic_response() -> None:
    class BrokenRepository(InMemoryTicketRepository):
        def list(self, *, status, limit, offset):
            raise RuntimeError("internal detail")

    client = TestClient(create_app(BrokenRepository()), raise_server_exceptions=False)
    response = client.get("/api/tickets")

    assert response.status_code == 500
    assert response.json() == {"detail": "An unexpected server error occurred."}
    assert "internal detail" not in response.text
