"""Support agent tools backed by the application's ticket repository."""

import re
from collections.abc import Callable
from typing import TypedDict
from uuid import UUID

from pydantic import ValidationError

from backend.database.repository import TicketRepository
from backend.models.schemas import (
    TicketCreate,
    TicketPriority,
    TicketStatus,
    TicketUpdate,
)


class FAQEntry(TypedDict):
    question: str
    keywords: set[str]
    answer: str


_FAQS: tuple[FAQEntry, ...] = (
    {
        "question": "How do I reset my password?",
        "keywords": {"password", "reset", "forgot", "login", "sign", "account"},
        "answer": (
            "Use the password reset link on the sign-in page. If the reset email "
            "does not arrive, check your spam folder or create a support ticket."
        ),
    },
    {
        "question": "How can I track an order?",
        "keywords": {"order", "track", "tracking", "shipment", "delivery", "package"},
        "answer": (
            "Check the tracking link in your order confirmation. If you cannot "
            "find it or the tracking information looks wrong, I can help create a ticket."
        ),
    },
    {
        "question": "How do I request a return or refund?",
        "keywords": {"return", "refund", "exchange", "money", "back"},
        "answer": (
            "Return and refund options depend on the order. Share the order details "
            "in a support ticket and the support team can review the applicable options."
        ),
    },
    {
        "question": "How can I get help with a billing issue?",
        "keywords": {"billing", "bill", "payment", "charged", "charge", "invoice"},
        "answer": (
            "I can help create a billing support ticket. Do not send full payment "
            "card numbers or security codes in chat."
        ),
    },
    {
        "question": "How do I contact customer support?",
        "keywords": {"support", "contact", "human", "person", "agent", "help"},
        "answer": (
            "Describe the issue and provide your email address to create a tracked "
            "support ticket. You can also ask me to escalate an existing ticket."
        ),
    },
)


_URGENT_PHRASES = (
    "account compromised",
    "hacked",
    "compromised",
    "security breach",
    "data breach",
    "identity theft",
    "payment fraud",
    "urgent",
    "emergency",
    "immediately",
    "system is down",
    "service outage",
)
_HIGH_PRIORITY_PHRASES = (
    "complaint",
    "complain",
    "broken",
    "not working",
    "cannot access",
    "can't access",
    "unable to",
    "charged twice",
    "charged incorrectly",
    "not received",
    "missing order",
    "failed",
    "error",
)
_QUESTION_STARTERS = ("how ", "what ", "where ", "when ", "why ", "can i ", "do i ")


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def search_faq(query: str) -> dict[str, object]:
    """Find the best matching answer in the local support FAQ."""
    query_tokens = _tokens(query)
    if not query_tokens:
        return {"found": False, "results": []}

    matches = [
        (len(query_tokens & faq["keywords"]), faq)
        for faq in _FAQS
    ]
    score, faq = max(matches, key=lambda match: match[0])
    if score == 0:
        return {"found": False, "results": []}
    return {
        "found": True,
        "results": [{"question": faq["question"], "answer": faq["answer"]}],
    }


def classify_priority(message: str) -> dict[str, str]:
    """Classify a support request as Low, Medium, High, or Urgent."""
    normalized = " ".join(message.lower().split())
    if any(phrase in normalized for phrase in _URGENT_PHRASES):
        priority, reason = "Urgent", "The message indicates a time-sensitive or security concern."
    elif any(phrase in normalized for phrase in _HIGH_PRIORITY_PHRASES):
        priority, reason = "High", "The message describes a complaint or service problem."
    elif normalized.startswith(_QUESTION_STARTERS):
        priority, reason = "Low", "The message appears to be a general information request."
    else:
        priority, reason = "Medium", "The message describes a standard support request."
    return {"priority": priority, "reason": reason}


def _parse_ticket_id(ticket_id: str) -> UUID | None:
    try:
        return UUID(ticket_id)
    except (ValueError, AttributeError):
        return None


def _parse_priority(priority: str) -> TicketPriority:
    normalized = priority.strip().lower()
    if normalized == "medium":
        return TicketPriority.MEDIUM
    if normalized == "normal":
        return TicketPriority.NORMAL
    return TicketPriority(normalized)


def create_ticket(
    subject: str | None = None,
    message: str | None = None,
    customer_email: str | None = None,
    customer_name: str | None = None,
    priority: str = "Medium",
    *,
    repository: TicketRepository,
) -> dict[str, object]:
    """Create a ticket only when subject, issue details, and customer email are available."""
    missing = [
        name
        for name, value in (
            ("subject", subject),
            ("message", message),
            ("customer_email", customer_email),
        )
        if not value or not value.strip()
    ]
    if missing:
        return {
            "success": False,
            "error": f"More information is needed: {', '.join(missing)}.",
        }
    if subject is None or message is None or customer_email is None:
        return {
            "success": False,
            "error": "A subject, issue description, and customer email are required.",
        }
    try:
        ticket_data = TicketCreate(
            subject=subject,
            message=message,
            customer_email=customer_email,
            customer_name=customer_name,
            priority=_parse_priority(priority),
        )
    except (ValidationError, ValueError) as exc:
        errors = exc.errors() if isinstance(exc, ValidationError) else []
        details = "; ".join(error["msg"] for error in errors) or "Invalid ticket details."
        return {"success": False, "error": details}

    ticket = repository.create(ticket_data)
    return {
        "success": True,
        "ticket_id": str(ticket.id),
        "status": ticket.status.value,
        "priority": ticket.priority.value,
        "message": "Ticket created successfully.",
    }


def get_ticket_status(
    ticket_id: str,
    *,
    repository: TicketRepository,
) -> dict[str, object]:
    """Retrieve the status and summary of an existing ticket."""
    parsed_id = _parse_ticket_id(ticket_id)
    ticket = repository.get(parsed_id) if parsed_id is not None else None
    if ticket is None:
        return {"success": False, "error": "Ticket not found. Check the ticket ID and try again."}
    return {
        "success": True,
        "ticket_id": str(ticket.id),
        "subject": ticket.subject,
        "status": ticket.status.value,
        "priority": ticket.priority.value,
        "updated_at": ticket.updated_at.isoformat(),
    }


def update_ticket(
    ticket_id: str,
    subject: str | None = None,
    message: str | None = None,
    customer_email: str | None = None,
    customer_name: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    *,
    repository: TicketRepository,
) -> dict[str, object]:
    """Update an existing ticket with the fields the customer supplied."""
    parsed_id = _parse_ticket_id(ticket_id)
    if parsed_id is None:
        return {"success": False, "error": "Ticket not found. Check the ticket ID and try again."}

    changes: dict[str, object] = {
        key: value
        for key, value in {
            "subject": subject,
            "message": message,
            "customer_email": customer_email,
            "customer_name": customer_name,
            "status": status,
            "priority": priority,
        }.items()
        if value is not None
    }
    if not changes:
        return {"success": False, "error": "Provide at least one ticket field to update."}
    if "status" in changes:
        changes["status"] = str(changes["status"]).lower()
    if "priority" in changes:
        try:
            changes["priority"] = _parse_priority(str(changes["priority"]))
        except ValueError:
            return {"success": False, "error": "Priority must be Low, Medium, High, or Urgent."}
    try:
        ticket_changes = TicketUpdate.model_validate(changes)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        return {"success": False, "error": details}

    ticket = repository.update(parsed_id, ticket_changes)
    if ticket is None:
        return {"success": False, "error": "Ticket not found. Check the ticket ID and try again."}
    return {
        "success": True,
        "ticket_id": str(ticket.id),
        "status": ticket.status.value,
        "priority": ticket.priority.value,
        "message": "Ticket updated successfully.",
    }


def escalate_to_human(
    ticket_id: str,
    *,
    repository: TicketRepository,
) -> dict[str, object]:
    """Assign an existing unresolved ticket to the human support queue."""
    parsed_id = _parse_ticket_id(ticket_id)
    ticket = repository.escalate(parsed_id) if parsed_id is not None else None
    if ticket is None:
        return {"success": False, "error": "Ticket not found. Check the ticket ID and try again."}
    return {
        "success": True,
        "ticket_id": str(ticket.id),
        "status": ticket.status.value,
        "assigned_to": ticket.assigned_to,
        "message": "Ticket escalated to the human support queue.",
    }


def build_tools(
    repository: TicketRepository,
) -> list[Callable[..., dict[str, object]]]:
    """Bind ticket tools to the same repository used by the API."""

    def bound_create_ticket(
        subject: str | None = None,
        message: str | None = None,
        customer_email: str | None = None,
        customer_name: str | None = None,
        priority: str = "Medium",
    ) -> dict[str, object]:
        return create_ticket(
            subject,
            message,
            customer_email,
            customer_name,
            priority,
            repository=repository,
        )

    def bound_get_ticket_status(ticket_id: str) -> dict[str, object]:
        return get_ticket_status(ticket_id, repository=repository)

    def bound_update_ticket(
        ticket_id: str,
        subject: str | None = None,
        message: str | None = None,
        customer_email: str | None = None,
        customer_name: str | None = None,
        status: str | None = None,
        priority: str | None = None,
    ) -> dict[str, object]:
        return update_ticket(
            ticket_id,
            subject,
            message,
            customer_email,
            customer_name,
            status,
            priority,
            repository=repository,
        )

    def bound_escalate_to_human(ticket_id: str) -> dict[str, object]:
        return escalate_to_human(ticket_id, repository=repository)

    bound_create_ticket.__name__ = "create_ticket"
    bound_create_ticket.__doc__ = create_ticket.__doc__
    bound_get_ticket_status.__name__ = "get_ticket_status"
    bound_get_ticket_status.__doc__ = get_ticket_status.__doc__
    bound_update_ticket.__name__ = "update_ticket"
    bound_update_ticket.__doc__ = update_ticket.__doc__
    bound_escalate_to_human.__name__ = "escalate_to_human"
    bound_escalate_to_human.__doc__ = escalate_to_human.__doc__

    return [
        search_faq,
        bound_create_ticket,
        bound_get_ticket_status,
        bound_update_ticket,
        classify_priority,
        bound_escalate_to_human,
    ]
