"""Support ticket endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.database.repository import TicketRepository
from backend.models.schemas import (
    Ticket,
    TicketCreate,
    TicketListResponse,
    TicketStatus,
    TicketUpdate,
)

from backend.routes.dependencies import get_ticket_repository

router = APIRouter(prefix="/tickets", tags=["tickets"])
Repository = Annotated[TicketRepository, Depends(get_ticket_repository)]


@router.post("", response_model=Ticket, status_code=status.HTTP_201_CREATED)
async def create_ticket(data: TicketCreate, repository: Repository) -> Ticket:
    return repository.create(data)


@router.get("", response_model=TicketListResponse)
async def list_tickets(
    repository: Repository,
    status_filter: Annotated[
        TicketStatus | None, Query(alias="status", description="Filter by ticket status.")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TicketListResponse:
    items, total = repository.list(status=status_filter, limit=limit, offset=offset)
    return TicketListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/{ticket_id}", response_model=Ticket)
async def get_ticket(ticket_id: UUID, repository: Repository) -> Ticket:
    ticket = repository.get(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return ticket


@router.put("/{ticket_id}", response_model=Ticket)
async def update_ticket(
    ticket_id: UUID,
    changes: TicketUpdate,
    repository: Repository,
) -> Ticket:
    ticket = repository.update(ticket_id, changes)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return ticket


@router.post("/{ticket_id}/escalate", response_model=Ticket)
async def escalate_ticket(ticket_id: UUID, repository: Repository) -> Ticket:
    ticket = repository.escalate(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return ticket
