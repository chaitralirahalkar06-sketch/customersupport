"""Customer chat endpoint backed by the Google ADK support agent."""

from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request

from backend.agent.agent import AgentConfigurationError, AgentExecutionError
from backend.models.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, http_request: Request) -> ChatResponse:
    conversation_id = request.conversation_id or uuid4()
    support_agent = http_request.app.state.support_agent
    try:
        reply = await support_agent.respond(
            request.message,
            conversation_id,
            request.customer_name,
        )
    except AgentConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AgentExecutionError as exc:
        raise HTTPException(
            status_code=502,
            detail="The support agent is temporarily unavailable.",
        ) from exc

    return ChatResponse(
        reply=reply,
        suggested_action="Include conversation_id in your next request to continue.",
        conversation_id=conversation_id,
    )
