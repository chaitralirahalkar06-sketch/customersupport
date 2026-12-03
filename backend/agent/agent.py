"""Google ADK customer-support agent and Gemini-backed conversation service."""

import logging
import os
from typing import Protocol
from uuid import UUID

from google.adk.agents import Agent
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from backend.database.repository import TicketRepository
from backend.agent.tools import build_tools

logger = logging.getLogger("supportsphere.agent")
APP_NAME = "supportsphere"

AGENT_INSTRUCTIONS = """
You are SupportSphere, a polite and practical customer-support agent.
Understand the customer's intent, answer clearly, and ask one concise question
when required information is missing.

For common questions, call search_faq before answering. Use its result as the
source of truth; do not invent product policies, refund timelines, or account
facts. If no FAQ matches, say so plainly and offer support-ticket follow-up.

For complaints and service problems, show empathy and call classify_priority.
To create a ticket, first collect a concise subject, issue details, and the
customer's email address. Ask for any missing required information before
calling create_ticket. Use the priority returned by classify_priority. Report
a ticket ID only when create_ticket returns success=true, and copy the exact
ID from that result. Never invent or guess ticket IDs.

For status checks, updates, or escalation, require the customer's existing
ticket ID and call the matching tool first. Describe an update or escalation
as completed only when its tool returns success=true. For unresolved problems,
offer escalation to a human and use escalate_to_human only with an existing
ticket ID. If an operation fails, explain the failure and ask for the next
needed detail; never claim it succeeded.

Never ask for passwords, full card numbers, security codes, or other secrets.
Do not claim to be human. Keep responses calm, respectful, and understandable.
""".strip()


class AgentError(Exception):
    """Base error for customer-support agent failures."""


class AgentConfigurationError(AgentError):
    """Raised when the Gemini API credential is not configured."""


class AgentExecutionError(AgentError):
    """Raised when the ADK/Gemini agent cannot return a response."""


class SupportAgentService(Protocol):
    async def respond(
        self,
        message: str,
        conversation_id: UUID,
        customer_name: str | None = None,
    ) -> str: ...


class SupportAgent:
    """Run a Gemini ADK agent with tools bound to the API's ticket repository."""

    def __init__(
        self,
        repository: TicketRepository,
        *,
        model: str | BaseLlm | None = None,
    ) -> None:
        self._api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        self._agent = Agent(
            name="supportsphere_support_agent",
            model=model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
            description="Customer-support agent for FAQs and ticket lifecycle tasks.",
            instruction=AGENT_INSTRUCTIONS,
            tools=build_tools(repository),
        )
        self._runner = Runner(
            agent=self._agent,
            app_name=APP_NAME,
            session_service=InMemorySessionService(),
            auto_create_session=True,
        )

    async def respond(
        self,
        message: str,
        conversation_id: UUID,
        customer_name: str | None = None,
    ) -> str:
        if not self._api_key:
            raise AgentConfigurationError(
                "Set GOOGLE_API_KEY (or GEMINI_API_KEY) to enable the support agent."
            )
        if not os.getenv("GOOGLE_API_KEY"):
            os.environ["GOOGLE_API_KEY"] = self._api_key
        os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "FALSE")

        user_message = (
            f"Customer name: {customer_name}\nMessage: {message}"
            if customer_name
            else message
        )
        content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_message)],
        )
        response_text = ""
        try:
            events = self._runner.run_async(
                user_id=str(conversation_id),
                session_id=str(conversation_id),
                new_message=content,
            )
            async for event in events:
                if event.is_final_response() and event.content and event.content.parts:
                    response_text = "".join(
                        part.text for part in event.content.parts if part.text
                    ).strip()
        except Exception as exc:
            logger.exception("ADK invocation failed for conversation %s", conversation_id)
            raise AgentExecutionError(
                "The support agent could not complete this request."
            ) from exc

        if not response_text:
            raise AgentExecutionError("The support agent returned no response.")
        return response_text
