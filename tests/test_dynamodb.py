"""Tests for the mocked DynamoDB ticket repository."""

from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import UUID

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from backend.database.dynamodb import (
    DynamoDBDataError,
    DynamoDBTicketRepository,
    DynamoDBUnavailableError,
)
from backend.database.repository import InMemoryTicketRepository
from backend.main import create_app
from backend.models.schemas import (
    Ticket,
    TicketCreate,
    TicketPriority,
    TicketStatus,
    TicketUpdate,
)


TABLE_NAME = "supportsphere-test-tickets"
REGION_NAME = "us-east-1"


def _repository(table: Mock) -> DynamoDBTicketRepository:
    return DynamoDBTicketRepository(TABLE_NAME, REGION_NAME, table=table)


def _item(
    ticket_id: str,
    created_at: str,
    *,
    status: str = "open",
    priority: str = "normal",
) -> dict[str, str | None]:
    return {
        "id": ticket_id,
        "subject": "Login issue",
        "message": "I cannot sign in.",
        "customer_email": "customer@example.com",
        "customer_name": None,
        "status": status,
        "priority": priority,
        "created_at": created_at,
        "updated_at": created_at,
        "escalated_at": None,
        "assigned_to": None,
    }


def test_create_serializes_every_ticket_field_for_dynamodb() -> None:
    table = Mock()
    repository = _repository(table)

    created = repository.create(
        TicketCreate(
            subject="Payment question",
            message="Please review this payment.",
            customer_email="customer@example.com",
            priority=TicketPriority.URGENT,
        )
    )

    stored = table.put_item.call_args.kwargs["Item"]
    assert set(stored) == set(Ticket.model_fields)
    assert stored["id"] == str(created.id)
    assert stored["priority"] == "urgent"
    assert stored["status"] == "open"
    assert datetime.fromisoformat(stored["created_at"].replace("Z", "+00:00")) == created.created_at
    assert datetime.fromisoformat(stored["updated_at"].replace("Z", "+00:00")) == created.updated_at
    assert stored["customer_name"] is None
    assert stored["escalated_at"] is None
    assert Ticket.model_validate(stored) == created


def test_get_converts_uuid_enum_datetime_and_nullable_fields() -> None:
    ticket_id = UUID("00000000-0000-0000-0000-000000000001")
    timestamp = "2026-01-02T03:04:05+00:00"
    table = Mock()
    table.get_item.return_value = {
        "Item": _item(
            str(ticket_id),
            timestamp,
            status="in_progress",
            priority="high",
        )
    }

    ticket = _repository(table).get(ticket_id)

    assert ticket is not None
    assert ticket.id == ticket_id
    assert ticket.status is TicketStatus.IN_PROGRESS
    assert ticket.priority is TicketPriority.HIGH
    assert ticket.created_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert ticket.customer_name is None
    table.get_item.assert_called_once_with(
        Key={"id": str(ticket_id)},
        ConsistentRead=True,
    )


def test_get_returns_none_when_ticket_is_missing() -> None:
    table = Mock()
    table.get_item.return_value = {}

    assert _repository(table).get(UUID(int=1)) is None


def test_list_scans_every_page_before_applying_offset_and_total() -> None:
    first_id = "00000000-0000-0000-0000-000000000001"
    second_id = "00000000-0000-0000-0000-000000000002"
    third_id = "00000000-0000-0000-0000-000000000003"
    table = Mock()
    table.scan.side_effect = [
        {
            "Items": [
                _item(first_id, "2026-01-01T00:00:00+00:00", status="resolved"),
                _item(second_id, "2026-01-02T00:00:00+00:00", status="resolved"),
            ],
            "LastEvaluatedKey": {"id": second_id},
        },
        {
            "Items": [
                _item(third_id, "2026-01-03T00:00:00+00:00", status="resolved"),
            ],
        },
    ]

    items, total = _repository(table).list(
        status=TicketStatus.RESOLVED,
        limit=1,
        offset=1,
    )

    assert total == 3
    assert [str(ticket.id) for ticket in items] == [second_id]
    assert table.scan.call_count == 2
    first_scan, second_scan = [call.kwargs for call in table.scan.call_args_list]
    assert first_scan["ConsistentRead"] is True
    assert first_scan["FilterExpression"].get_expression()["values"][1] == "resolved"
    assert second_scan["ExclusiveStartKey"] == {"id": second_id}


def test_list_rejects_malformed_ticket_items_instead_of_skipping_them() -> None:
    table = Mock()
    table.scan.return_value = {"Items": [{"id": "incomplete"}]}

    with pytest.raises(DynamoDBDataError, match="incomplete ticket"):
        _repository(table).list(status=None, limit=10, offset=0)


def test_update_serializes_values_and_applies_escalation_fields() -> None:
    ticket_id = UUID("00000000-0000-0000-0000-000000000004")
    timestamp = "2026-01-02T03:04:05+00:00"
    table = Mock()
    table.update_item.return_value = {
        "Attributes": _item(
            str(ticket_id),
            timestamp,
            status="escalated",
            priority="urgent",
        )
        | {
            "subject": "Urgent payment question",
            "updated_at": timestamp,
            "escalated_at": timestamp,
            "assigned_to": "human_support",
        }
    }

    updated = _repository(table).update(
        ticket_id,
        TicketUpdate(
            subject="Urgent payment question",
            status=TicketStatus.ESCALATED,
            priority=TicketPriority.URGENT,
        ),
    )

    assert updated is not None
    assert updated.subject == "Urgent payment question"
    assert updated.status is TicketStatus.ESCALATED
    assert updated.priority is TicketPriority.URGENT
    assert updated.escalated_at is not None
    assert updated.assigned_to == "human_support"

    request = table.update_item.call_args.kwargs
    assert request["Key"] == {"id": str(ticket_id)}
    assert request["ReturnValues"] == "ALL_NEW"
    assert request["ConditionExpression"] is not None
    assert "if_not_exists(#escalated_at, :escalated_at)" in request["UpdateExpression"]
    assert "Urgent payment question" in request["ExpressionAttributeValues"].values()
    assert "urgent" in request["ExpressionAttributeValues"].values()


def test_escalate_is_idempotent_for_an_already_escalated_ticket() -> None:
    ticket_id = UUID("00000000-0000-0000-0000-000000000005")
    table = Mock()
    table.get_item.return_value = {
        "Item": _item(
            str(ticket_id),
            "2026-01-02T03:04:05+00:00",
            status="escalated",
        )
        | {
            "escalated_at": "2026-01-02T03:04:05+00:00",
            "assigned_to": "human_support",
        }
    }

    result = _repository(table).escalate(ticket_id)

    assert result is not None
    assert result.status is TicketStatus.ESCALATED
    table.update_item.assert_not_called()


def test_escalate_updates_an_open_ticket() -> None:
    ticket_id = UUID("00000000-0000-0000-0000-000000000006")
    timestamp = "2026-01-02T03:04:05+00:00"
    table = Mock()
    table.get_item.return_value = {
        "Item": _item(str(ticket_id), timestamp),
    }
    table.update_item.return_value = {
        "Attributes": _item(
            str(ticket_id),
            timestamp,
            status="escalated",
        )
        | {
            "escalated_at": timestamp,
            "assigned_to": "human_support",
        }
    }

    ticket = _repository(table).escalate(ticket_id)

    assert ticket is not None
    assert ticket.status is TicketStatus.ESCALATED
    assert ticket.escalated_at == datetime.fromisoformat(timestamp)
    assert ticket.assigned_to == "human_support"
    table.update_item.assert_called_once()


def test_escalate_returns_none_when_ticket_is_missing() -> None:
    table = Mock()
    table.get_item.return_value = {}

    assert _repository(table).escalate(UUID(int=7)) is None
    table.update_item.assert_not_called()


def test_update_returns_none_when_ticket_does_not_exist() -> None:
    table = Mock()
    table.update_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Missing"}},
        "UpdateItem",
    )

    assert _repository(table).update(UUID(int=8), TicketUpdate(subject="New subject")) is None


def test_dynamodb_failures_are_reported_without_service_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    table = Mock()
    table.get_item.side_effect = ClientError(
        {
            "Error": {
                "Code": "ServiceUnavailable",
                "Message": "sensitive-service-detail",
            }
        },
        "GetItem",
    )

    with pytest.raises(DynamoDBUnavailableError, match="DynamoDB request failed"):
        _repository(table).get(UUID(int=9))

    assert "sensitive-service-detail" not in caplog.text


def test_app_defaults_to_in_memory_without_creating_aws_resource(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SUPPORTSPHERE_DATABASE", raising=False)
    resource = Mock(side_effect=AssertionError("AWS must not be accessed"))
    monkeypatch.setattr("backend.database.dynamodb.boto3.resource", resource)

    app = create_app()

    assert isinstance(app.state.ticket_repository, InMemoryTicketRepository)
    resource.assert_not_called()


def test_dynamodb_app_selection_is_lazy_and_requires_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SUPPORTSPHERE_DATABASE", "dynamodb")
    monkeypatch.setenv("AWS_REGION", REGION_NAME)
    monkeypatch.setenv("DYNAMODB_TABLE_NAME", TABLE_NAME)
    resource = Mock(side_effect=AssertionError("AWS must not be accessed at startup"))
    monkeypatch.setattr("backend.database.dynamodb.boto3.resource", resource)

    app = create_app()

    assert isinstance(app.state.ticket_repository, DynamoDBTicketRepository)
    resource.assert_not_called()

    monkeypatch.delenv("DYNAMODB_TABLE_NAME")
    with pytest.raises(ValueError, match="DYNAMODB_TABLE_NAME"):
        create_app()


def test_dynamodb_configuration_rejects_unknown_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SUPPORTSPHERE_DATABASE", "unknown")

    with pytest.raises(ValueError, match="SUPPORTSPHERE_DATABASE"):
        create_app()


def test_unavailable_storage_returns_a_generic_service_error() -> None:
    table = Mock()
    table.scan.side_effect = ClientError(
        {"Error": {"Code": "ServiceUnavailable", "Message": "internal service detail"}},
        "Scan",
    )
    client = TestClient(create_app(_repository(table)))

    response = client.get("/api/tickets")

    assert response.status_code == 503
    assert response.json() == {"detail": "Ticket storage is temporarily unavailable."}
    assert "internal service detail" not in response.text


def test_invalid_dynamodb_ticket_data_returns_generic_server_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    table = Mock()
    table.scan.return_value = {
        "Items": [
            {
                "id": "private-ticket-record-sentinel",
                "subject": "private-ticket-subject-sentinel",
            }
        ]
    }
    client = TestClient(create_app(_repository(table)))

    response = client.get("/api/tickets")

    assert response.status_code == 500
    assert response.json() == {"detail": "An unexpected server error occurred."}
    assert "private-ticket-record-sentinel" not in response.text
    assert "private-ticket-subject-sentinel" not in response.text
    assert "private-ticket-record-sentinel" not in caplog.text
    assert "private-ticket-subject-sentinel" not in caplog.text
