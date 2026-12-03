"""Tests for the SupportSphere AI agent tools."""

import asyncio
from collections.abc import AsyncGenerator
from uuid import UUID

import pytest
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import PrivateAttr

from backend.agent.agent import AgentConfigurationError, SupportAgent
from backend.agent.tools import (
    build_tools,
    classify_priority,
    create_ticket,
    escalate_to_human,
    get_ticket_status,
    search_faq,
    update_ticket,
)
from backend.database.repository import InMemoryTicketRepository
from backend.models.schemas import TicketStatus


@pytest.fixture
def repository() -> InMemoryTicketRepository:
    return InMemoryTicketRepository()


def test_faq_search_returns_a_matching_password_answer() -> None:
    result = search_faq("How do I reset my password?")

    assert result["found"] is True
    assert result["results"][0]["question"] == "How do I reset my password?"


def test_faq_search_reports_when_it_has_no_answer() -> None:
    assert search_faq("What is the meaning of life?") == {
        "found": False,
        "results": [],
    }


@pytest.mark.parametrize(
    "message,expected",
    [
        ("How do I change my profile picture?", "Low"),
        ("I need help with an order", "Medium"),
        ("I want to complain: my order never arrived", "High"),
        ("My account was hacked and payment details are at risk", "Urgent"),
    ],
)
def test_priority_tool_classifies_support_requests(
    message: str, expected: str
) -> None:
    assert classify_priority(message)["priority"] == expected


def test_agent_registers_every_repository_backed_tool(
    repository: InMemoryTicketRepository,
) -> None:
    tools = build_tools(repository)

    assert {tool.__name__ for tool in tools} == {
        "search_faq",
        "create_ticket",
        "get_ticket_status",
        "update_ticket",
        "classify_priority",
        "escalate_to_human",
    }


def test_ticket_creation_returns_only_the_repository_created_id(
    repository: InMemoryTicketRepository,
) -> None:
    result = create_ticket(
        subject="Missing order",
        message="My order has not arrived.",
        customer_email="customer@example.com",
        priority="High",
        repository=repository,
    )

    assert result["success"] is True
    ticket_id = UUID(result["ticket_id"])
    ticket = repository.get(ticket_id)
    assert ticket is not None
    assert ticket.subject == "Missing order"
    assert ticket.priority.value == "high"


def test_ticket_creation_requests_missing_information_without_creating(
    repository: InMemoryTicketRepository,
) -> None:
    result = create_ticket(
        subject="Missing order",
        message="My order has not arrived.",
        repository=repository,
    )

    assert result["success"] is False
    assert "customer_email" in result["error"]
    assert "ticket_id" not in result
    tickets, total = repository.list(status=None, limit=10, offset=0)
    assert total == 0
    assert tickets == []


def test_ticket_status_lookup_uses_the_existing_ticket(
    repository: InMemoryTicketRepository,
) -> None:
    created = create_ticket(
        subject="Cannot sign in",
        message="The sign-in page shows an error.",
        customer_email="customer@example.com",
        repository=repository,
    )

    result = get_ticket_status(created["ticket_id"], repository=repository)

    assert result["success"] is True
    assert result["ticket_id"] == created["ticket_id"]
    assert result["status"] == "open"


def test_ticket_status_lookup_does_not_invent_missing_tickets(
    repository: InMemoryTicketRepository,
) -> None:
    result = get_ticket_status(
        "00000000-0000-0000-0000-000000000000",
        repository=repository,
    )

    assert result["success"] is False
    assert "ticket_id" not in result


def test_ticket_update_changes_persisted_ticket(
    repository: InMemoryTicketRepository,
) -> None:
    created = create_ticket(
        subject="Payment question",
        message="I have a billing question.",
        customer_email="customer@example.com",
        repository=repository,
    )

    result = update_ticket(
        created["ticket_id"],
        status="in_progress",
        subject="Payment clarification",
        repository=repository,
    )
    updated = repository.get(UUID(created["ticket_id"]))

    assert result["success"] is True
    assert updated is not None
    assert updated.subject == "Payment clarification"
    assert updated.status == TicketStatus.IN_PROGRESS


def test_escalation_assigns_ticket_to_human_support_queue(
    repository: InMemoryTicketRepository,
) -> None:
    created = create_ticket(
        subject="Unresolved account issue",
        message="I still cannot sign in.",
        customer_email="customer@example.com",
        repository=repository,
    )

    result = escalate_to_human(created["ticket_id"], repository=repository)
    ticket = repository.get(UUID(created["ticket_id"]))

    assert result["success"] is True
    assert result["assigned_to"] == "human_support"
    assert ticket is not None
    assert ticket.status == TicketStatus.ESCALATED
    assert ticket.assigned_to == "human_support"


def test_agent_requires_a_gemini_api_key(
    repository: InMemoryTicketRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    agent = SupportAgent(repository)

    with pytest.raises(AgentConfigurationError):
        asyncio.run(
            agent.respond(
                "Hello",
                UUID("00000000-0000-0000-0000-000000000001"),
            )
        )


def test_adk_runner_executes_ticket_tool_and_uses_its_result(
    repository: InMemoryTicketRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class TicketCreatingModel(BaseLlm):
        model: str = "supportsphere-test-model"
        _tool_called: bool = PrivateAttr(default=False)
        _last_request_contents: list[types.Content] = PrivateAttr(default_factory=list)

        async def generate_content_async(
            self,
            llm_request: LlmRequest,
            stream: bool = False,
        ) -> AsyncGenerator[LlmResponse, None]:
            del stream
            self._last_request_contents = llm_request.contents
            if not self._tool_called:
                self._tool_called = True
                yield LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part.from_function_call(
                                name="create_ticket",
                                args={
                                    "subject": "Order complaint",
                                    "message": "My order has not arrived.",
                                    "customer_email": "customer@example.com",
                                    "priority": "High",
                                },
                            )
                        ],
                    )
                )
                return

            function_result = next(
                part.function_response.response
                for content in self._last_request_contents
                for part in content.parts or []
                if part.function_response is not None
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part(text=f"Created ticket {function_result['ticket_id']}.")],
                )
            )

    monkeypatch.setenv("GOOGLE_API_KEY", "unit-test-key")
    agent = SupportAgent(repository, model=TicketCreatingModel())

    response = asyncio.run(
        agent.respond(
            "I want to complain about my missing order.",
            UUID("00000000-0000-0000-0000-000000000002"),
        )
    )

    tickets, total = repository.list(status=None, limit=10, offset=0)
    assert total == 1
    assert tickets[0].subject == "Order complaint"
    assert str(tickets[0].id) in response


def test_adk_runner_uses_faq_tool_before_answering(
    repository: InMemoryTicketRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FAQModel(BaseLlm):
        model: str = "supportsphere-faq-test-model"
        _tool_called: bool = PrivateAttr(default=False)
        _last_request_contents: list[types.Content] = PrivateAttr(default_factory=list)

        async def generate_content_async(
            self,
            llm_request: LlmRequest,
            stream: bool = False,
        ) -> AsyncGenerator[LlmResponse, None]:
            del stream
            self._last_request_contents = llm_request.contents
            if not self._tool_called:
                self._tool_called = True
                yield LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part.from_function_call(
                                name="search_faq",
                                args={"query": "How do I reset my password?"},
                            )
                        ],
                    )
                )
                return

            faq_result = next(
                part.function_response.response
                for content in self._last_request_contents
                for part in content.parts or []
                if part.function_response is not None
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part(text=faq_result["results"][0]["answer"])],
                )
            )

    monkeypatch.setenv("GOOGLE_API_KEY", "unit-test-key")
    agent = SupportAgent(repository, model=FAQModel())

    response = asyncio.run(
        agent.respond(
            "How do I reset my password?",
            UUID("00000000-0000-0000-0000-000000000003"),
        )
    )

    assert "password reset link" in response
    _, total = repository.list(status=None, limit=10, offset=0)
    assert total == 0
