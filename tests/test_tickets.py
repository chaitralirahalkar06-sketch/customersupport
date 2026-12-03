"""Tests for support ticket creation and lifecycle operations."""

import pytest
from fastapi.testclient import TestClient

from backend.database.repository import InMemoryTicketRepository
from backend.main import create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(InMemoryTicketRepository()))


def create_ticket(client: TestClient, **overrides: str) -> dict[str, object]:
    payload: dict[str, str] = {
        "subject": "Login issue",
        "message": "I cannot sign in to my account.",
        "customer_email": "customer@example.com",
    }
    payload.update(overrides)
    response = client.post("/api/tickets", json=payload)
    assert response.status_code == 201
    return response.json()


def test_create_and_retrieve_ticket(client: TestClient) -> None:
    created = create_ticket(client, customer_name="Sam")

    response = client.get(f"/api/tickets/{created['id']}")

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]
    assert response.json()["status"] == "open"
    assert response.json()["customer_name"] == "Sam"
    assert response.json()["created_at"] == response.json()["updated_at"]


def test_list_tickets_supports_status_filter_and_pagination(
    client: TestClient,
) -> None:
    first = create_ticket(client)
    second = create_ticket(client, subject="Billing question")
    client.put(f"/api/tickets/{first['id']}", json={"status": "resolved"})

    response = client.get("/api/tickets", params={"status": "resolved", "limit": 1})
    page = response.json()

    assert response.status_code == 200
    assert page["total"] == 1
    assert len(page["items"]) == 1
    assert page["items"][0]["id"] == first["id"]

    all_tickets = client.get("/api/tickets", params={"limit": 1, "offset": 1}).json()
    assert all_tickets["total"] == 2
    assert len(all_tickets["items"]) == 1
    assert all_tickets["items"][0]["id"] in {first["id"], second["id"]}


def test_update_ticket_changes_fields_and_timestamp(client: TestClient) -> None:
    created = create_ticket(client)

    response = client.put(
        f"/api/tickets/{created['id']}",
        json={"subject": "Updated login issue", "status": "in_progress"},
    )

    assert response.status_code == 200
    assert response.json()["subject"] == "Updated login issue"
    assert response.json()["status"] == "in_progress"
    assert response.json()["updated_at"] >= created["updated_at"]


@pytest.mark.parametrize("payload", [{}, {"customer_email": None}, {"subject": ""}])
def test_update_rejects_empty_or_invalid_changes(
    client: TestClient, payload: dict[str, object]
) -> None:
    created = create_ticket(client)
    response = client.put(f"/api/tickets/{created['id']}", json=payload)

    assert response.status_code == 422


def test_update_can_clear_optional_customer_name(client: TestClient) -> None:
    created = create_ticket(client, customer_name="Sam")

    response = client.put(
        f"/api/tickets/{created['id']}",
        json={"customer_name": None},
    )

    assert response.status_code == 200
    assert response.json()["customer_name"] is None


def test_escalate_ticket_and_keep_escalation_time_on_retry(
    client: TestClient,
) -> None:
    created = create_ticket(client)

    first = client.post(f"/api/tickets/{created['id']}/escalate").json()
    second = client.post(f"/api/tickets/{created['id']}/escalate").json()

    assert first["status"] == "escalated"
    assert first["escalated_at"] is not None
    assert first["assigned_to"] == "human_support"
    assert second["escalated_at"] == first["escalated_at"]


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/tickets/00000000-0000-0000-0000-000000000000"),
        ("put", "/api/tickets/00000000-0000-0000-0000-000000000000"),
        ("post", "/api/tickets/00000000-0000-0000-0000-000000000000/escalate"),
    ],
)
def test_ticket_operations_return_404_for_missing_ids(
    client: TestClient, method: str, path: str
) -> None:
    response = client.request(
        method.upper(),
        path,
        json={"status": "resolved"} if method == "put" else None,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Ticket not found."


def test_ticket_endpoints_validate_ids_and_query_parameters(client: TestClient) -> None:
    assert client.get("/api/tickets/not-a-uuid").status_code == 422
    assert client.get("/api/tickets", params={"limit": 0}).status_code == 422
    assert client.get("/api/tickets", params={"status": "unknown"}).status_code == 422
