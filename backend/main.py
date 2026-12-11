"""SupportSphere FastAPI application."""

import logging
import os
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.agent.agent import (
    SupportAgent,
    SupportAgentService,
)
from backend.database.dynamodb import (
    DynamoDBDataError,
    DynamoDBTicketRepository,
    DynamoDBUnavailableError,
)
from backend.database.repository import InMemoryTicketRepository, TicketRepository
from backend.routes.chat import router as chat_router
from backend.routes.tickets import router as tickets_router

logger = logging.getLogger("supportsphere")
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000,"
    "http://127.0.0.1:3000,"
    "http://localhost:8000,"
    "http://127.0.0.1:8000"
)


def _load_environment() -> None:
    load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")


def _create_default_app() -> FastAPI:
    _load_environment()
    return create_app()


def _configured_cors_origins() -> list[str]:
    configured = os.getenv("SUPPORTSPHERE_CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    origins = [origin.strip().rstrip("/") for origin in configured.split(",") if origin.strip()]

    for origin in origins:
        parsed = urlsplit(origin)
        if (
            origin == "*"
            or parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise ValueError(
                "SUPPORTSPHERE_CORS_ORIGINS must contain explicit HTTP(S) origins "
                "without paths or wildcards."
            )
        try:
            parsed.port
        except ValueError as exc:
            raise ValueError("SUPPORTSPHERE_CORS_ORIGINS contains an invalid port.") from exc

    return origins


def _configured_ticket_repository() -> TicketRepository:
    database = os.getenv("SUPPORTSPHERE_DATABASE", "memory").strip().lower()
    if database == "memory":
        return InMemoryTicketRepository()
    if database == "dynamodb":
        return DynamoDBTicketRepository()
    raise ValueError("SUPPORTSPHERE_DATABASE must be 'memory' or 'dynamodb'.")


def create_app(
    repository: TicketRepository | None = None,
    support_agent: SupportAgentService | None = None,
) -> FastAPI:
    """Create an application with an injectable repository and support agent."""
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    application = FastAPI(
        title="SupportSphere API",
        description="Customer support chat and ticket management API.",
        version="1.0.0",
    )
    application.mount(
        "/static",
        StaticFiles(directory=FRONTEND_DIR),
        name="static",
    )
    ticket_repository = (
        repository if repository is not None else _configured_ticket_repository()
    )
    application.state.ticket_repository = ticket_repository
    application.state.support_agent = (
        support_agent if support_agent is not None else SupportAgent(ticket_repository)
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=_configured_cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @application.middleware("http")
    async def log_requests(request: Request, call_next):
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled request error for %s %s", request.method, request.url.path)
            raise
        logger.info(
            "%s %s returned %d in %.3f seconds",
            request.method,
            request.url.path,
            response.status_code,
            perf_counter() - started,
        )
        return response

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        del request
        errors = [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})

    @application.exception_handler(DynamoDBUnavailableError)
    async def storage_unavailable_handler(
        request: Request, exc: DynamoDBUnavailableError
    ) -> JSONResponse:
        del request, exc
        return JSONResponse(
            status_code=503,
            content={"detail": "Ticket storage is temporarily unavailable."},
        )

    @application.exception_handler(DynamoDBDataError)
    async def invalid_ticket_data_handler(
        request: Request, exc: DynamoDBDataError
    ) -> JSONResponse:
        del request, exc
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred."},
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application error for %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred."},
        )

    @application.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/", include_in_schema=False)
    async def landing_page() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    @application.get("/chat", include_in_schema=False)
    async def chat_page() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "chat.html")

    @application.get("/dashboard", include_in_schema=False)
    async def dashboard_page() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "dashboard.html")

    @application.get("/admin", include_in_schema=False)
    async def admin_page() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "admin.html")

    application.include_router(chat_router, prefix="/api")
    application.include_router(tickets_router, prefix="/api")
    return application


app = _create_default_app()
