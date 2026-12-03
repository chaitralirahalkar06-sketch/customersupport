"""Shared route dependencies."""

from fastapi import Request

from backend.database.repository import TicketRepository


def get_ticket_repository(request: Request) -> TicketRepository:
    return request.app.state.ticket_repository
