"""Customer chat endpoint."""

from fastapi import APIRouter

from backend.models.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """Acknowledge customer requests and guide customers to tracked support."""
    greeting = f" {request.customer_name}" if request.customer_name else ""
    return ChatResponse(
        reply=(
            f"Thanks{greeting} for contacting SupportSphere. Your request has been received. "
            "For a tracked follow-up, submit a support ticket with the same details."
        ),
        suggested_action="Create a ticket at POST /api/tickets.",
    )
