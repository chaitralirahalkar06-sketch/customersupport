"""Validated API request and response models."""

from datetime import datetime
from enum import Enum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TicketStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"
    ESCALATED = "escalated"


class TicketPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


NonEmptyText = Annotated[str, Field(min_length=1, max_length=5000)]


class ChatRequest(APIModel):
    message: NonEmptyText
    customer_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    conversation_id: UUID | None = None


class ChatResponse(APIModel):
    reply: str
    suggested_action: str
    conversation_id: UUID


class TicketCreate(APIModel):
    subject: Annotated[str, Field(min_length=1, max_length=150)]
    message: NonEmptyText
    customer_email: EmailStr
    customer_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    priority: TicketPriority = TicketPriority.NORMAL


class TicketUpdate(APIModel):
    subject: Annotated[str, Field(min_length=1, max_length=150)] | None = None
    message: NonEmptyText | None = None
    customer_email: EmailStr | None = None
    customer_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    status: TicketStatus | None = None
    priority: TicketPriority | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> "TicketUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        nullable_fields = {"customer_name"}
        cleared_required_fields = self.model_fields_set - nullable_fields
        if any(getattr(self, field) is None for field in cleared_required_fields):
            raise ValueError("Only customer_name may be cleared.")
        return self


class Ticket(APIModel):
    id: UUID
    subject: str
    message: str
    customer_email: EmailStr
    customer_name: str | None = None
    status: TicketStatus = TicketStatus.OPEN
    priority: TicketPriority = TicketPriority.NORMAL
    created_at: datetime
    updated_at: datetime
    escalated_at: datetime | None = None
    assigned_to: str | None = None


class TicketListResponse(APIModel):
    items: list[Ticket]
    total: int
    limit: int
    offset: int
