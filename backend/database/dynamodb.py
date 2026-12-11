"""DynamoDB-backed ticket persistence."""

import logging
import os
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import ValidationError

from backend.database.repository import TicketRepository
from backend.models.schemas import Ticket, TicketCreate, TicketStatus, TicketUpdate

logger = logging.getLogger(__name__)

_TICKET_FIELDS = frozenset(Ticket.model_fields)


class DynamoDBUnavailableError(RuntimeError):
    """Raised when a DynamoDB operation cannot be completed."""


class DynamoDBDataError(RuntimeError):
    """Raised when a stored DynamoDB item cannot be represented as a ticket."""


class DynamoDBTicketRepository(TicketRepository):
    """TicketRepository implementation using a configured DynamoDB table."""

    def __init__(
        self,
        table_name: str | None = None,
        region_name: str | None = None,
        *,
        table: Any | None = None,
    ) -> None:
        self.table_name = table_name or os.getenv("DYNAMODB_TABLE_NAME")
        self.region_name = region_name or os.getenv("AWS_REGION")
        if not self.table_name:
            raise ValueError("DYNAMODB_TABLE_NAME must be configured for DynamoDB.")
        if not self.region_name:
            raise ValueError("AWS_REGION must be configured for DynamoDB.")

        self._table = table
        self._resource: Any | None = None

    def create(self, data: TicketCreate) -> Ticket:
        now = datetime.now(timezone.utc)
        ticket = Ticket(
            id=uuid4(),
            **data.model_dump(),
            created_at=now,
            updated_at=now,
        )
        try:
            self._table_or_create().put_item(
                Item=ticket.model_dump(mode="json"),
                ConditionExpression=Attr("id").not_exists(),
            )
        except (BotoCoreError, ClientError):
            self._raise_unavailable()
        return ticket

    def list(
        self, *, status: TicketStatus | None, limit: int, offset: int
    ) -> tuple[list[Ticket], int]:
        table = self._table_or_create()
        scan_args: dict[str, Any] = {"ConsistentRead": True}
        if status is not None:
            scan_args["FilterExpression"] = Attr("status").eq(status.value)

        items: list[Ticket] = []
        while True:
            try:
                response = table.scan(**scan_args)
            except (BotoCoreError, ClientError):
                self._raise_unavailable()

            page_items = response.get("Items")
            if not isinstance(page_items, list):
                raise DynamoDBDataError("DynamoDB returned an invalid scan response.")
            items.extend(self._ticket_from_item(item) for item in page_items)

            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_args["ExclusiveStartKey"] = last_key

        items.sort(
            key=lambda ticket: (
                self._timestamp(ticket.created_at),
                str(ticket.id),
            ),
            reverse=True,
        )
        total = len(items)
        return items[offset : offset + limit], total

    def get(self, ticket_id: UUID) -> Ticket | None:
        try:
            response = self._table_or_create().get_item(
                Key={"id": str(ticket_id)},
                ConsistentRead=True,
            )
        except (BotoCoreError, ClientError):
            self._raise_unavailable()

        item = response.get("Item")
        return self._ticket_from_item(item) if item is not None else None

    def update(self, ticket_id: UUID, changes: TicketUpdate) -> Ticket | None:
        values = changes.model_dump(mode="json", exclude_unset=True)
        return self._update(ticket_id, values)

    def escalate(self, ticket_id: UUID) -> Ticket | None:
        current = self.get(ticket_id)
        if current is None or current.status == TicketStatus.ESCALATED:
            return current
        return self._update(ticket_id, {"status": TicketStatus.ESCALATED.value})

    def _update(self, ticket_id: UUID, changes: dict[str, Any]) -> Ticket | None:
        now = datetime.now(timezone.utc).isoformat()
        expression_names: dict[str, str] = {"#updated_at": "updated_at"}
        expression_values: dict[str, Any] = {":updated_at": now}
        assignments = ["#updated_at = :updated_at"]

        for index, (field, value) in enumerate(changes.items()):
            name_token = f"#field_{index}"
            value_token = f":value_{index}"
            expression_names[name_token] = field
            expression_values[value_token] = value
            assignments.append(f"{name_token} = {value_token}")

        if changes.get("status") == TicketStatus.ESCALATED.value:
            expression_names["#escalated_at"] = "escalated_at"
            expression_names["#assigned_to"] = "assigned_to"
            expression_values[":escalated_at"] = now
            expression_values[":assigned_to"] = "human_support"
            assignments.extend(
                [
                    "#escalated_at = if_not_exists(#escalated_at, :escalated_at)",
                    "#assigned_to = :assigned_to",
                ]
            )

        try:
            response = self._table_or_create().update_item(
                Key={"id": str(ticket_id)},
                UpdateExpression="SET " + ", ".join(assignments),
                ExpressionAttributeNames=expression_names,
                ExpressionAttributeValues=expression_values,
                ConditionExpression=Attr("id").exists(),
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return None
            self._raise_unavailable()
        except BotoCoreError:
            self._raise_unavailable()

        item = response.get("Attributes")
        if item is None:
            raise DynamoDBDataError("DynamoDB returned no ticket after an update.")
        return self._ticket_from_item(item)

    def _table_or_create(self) -> Any:
        if self._table is not None:
            return self._table
        try:
            if self._resource is None:
                self._resource = boto3.resource(
                    "dynamodb",
                    region_name=self.region_name,
                )
            self._table = self._resource.Table(self.table_name)
        except (BotoCoreError, ClientError):
            self._raise_unavailable()
        return self._table

    @staticmethod
    def _ticket_from_item(item: Any) -> Ticket:
        if not isinstance(item, dict) or not _TICKET_FIELDS.issubset(item):
            raise DynamoDBDataError("DynamoDB returned an incomplete ticket item.")
        try:
            return Ticket.model_validate(
                {field: item[field] for field in _TICKET_FIELDS}
            )
        except ValidationError:
            raise DynamoDBDataError("DynamoDB returned an invalid ticket item.") from None

    @staticmethod
    def _timestamp(value: datetime) -> float:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()

    @staticmethod
    def _raise_unavailable() -> None:
        logger.warning("DynamoDB request failed.")
        raise DynamoDBUnavailableError("DynamoDB request failed.") from None
