"""Ticket repository interface and local in-memory implementation."""

from datetime import datetime, timezone
from threading import RLock
from typing import Protocol
from uuid import UUID, uuid4

from backend.models.schemas import (
    Ticket,
    TicketCreate,
    TicketStatus,
    TicketUpdate,
)


class TicketRepository(Protocol):
    """Persistence operations required by the ticket API."""

    def create(self, data: TicketCreate) -> Ticket: ...

    def list(
        self, *, status: TicketStatus | None, limit: int, offset: int
    ) -> tuple[list[Ticket], int]: ...

    def get(self, ticket_id: UUID) -> Ticket | None: ...

    def update(self, ticket_id: UUID, changes: TicketUpdate) -> Ticket | None: ...

    def escalate(self, ticket_id: UUID) -> Ticket | None: ...


class InMemoryTicketRepository:
    """Thread-safe, process-local ticket storage for development and tests."""

    def __init__(self) -> None:
        self._tickets: dict[UUID, Ticket] = {}
        self._lock = RLock()

    def create(self, data: TicketCreate) -> Ticket:
        now = datetime.now(timezone.utc)
        ticket = Ticket(
            id=uuid4(),
            **data.model_dump(),
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._tickets[ticket.id] = ticket
        return ticket.model_copy(deep=True)

    def list(
        self, *, status: TicketStatus | None, limit: int, offset: int
    ) -> tuple[list[Ticket], int]:
        with self._lock:
            tickets = sorted(
                (
                    ticket
                    for ticket in self._tickets.values()
                    if status is None or ticket.status == status
                ),
                key=lambda ticket: ticket.created_at,
                reverse=True,
            )
            total = len(tickets)
            page = tickets[offset : offset + limit]
            return [ticket.model_copy(deep=True) for ticket in page], total

    def get(self, ticket_id: UUID) -> Ticket | None:
        with self._lock:
            ticket = self._tickets.get(ticket_id)
            return ticket.model_copy(deep=True) if ticket else None

    def update(self, ticket_id: UUID, changes: TicketUpdate) -> Ticket | None:
        with self._lock:
            current = self._tickets.get(ticket_id)
            if current is None:
                return None

            now = datetime.now(timezone.utc)
            updated_values = changes.model_dump(exclude_unset=True)
            if updated_values.get("status") == TicketStatus.ESCALATED:
                updated_values["escalated_at"] = current.escalated_at or now
                updated_values["assigned_to"] = "human_support"
            updated = current.model_copy(
                update={**updated_values, "updated_at": now},
                deep=True,
            )
            self._tickets[ticket_id] = updated
            return updated.model_copy(deep=True)

    def escalate(self, ticket_id: UUID) -> Ticket | None:
        with self._lock:
            current = self._tickets.get(ticket_id)
            if current is None:
                return None
            if current.status == TicketStatus.ESCALATED:
                return current.model_copy(deep=True)

            now = datetime.now(timezone.utc)
            escalated = current.model_copy(
                update={
                    "status": TicketStatus.ESCALATED,
                    "escalated_at": now,
                    "updated_at": now,
                    "assigned_to": "human_support",
                },
                deep=True,
            )
            self._tickets[ticket_id] = escalated
            return escalated.model_copy(deep=True)
