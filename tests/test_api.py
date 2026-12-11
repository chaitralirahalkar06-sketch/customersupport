"""Tests for the SupportSphere HTTP API."""

import os
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.agent.agent import AgentExecutionError
from backend.database.repository import InMemoryTicketRepository
from backend import main
from backend.main import create_app


class FakeSupportAgent:
    async def respond(
        self,
        message: str,
        conversation_id: UUID,
        customer_name: str | None = None,
    ) -> str:
        return f"Handled {message} for {customer_name or 'customer'}."


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(InMemoryTicketRepository()))


def test_project_dotenv_is_loaded_before_agent_initialization(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "project"
    backend_dir = project_root / "backend"
    backend_dir.mkdir(parents=True)
    (backend_dir / "main.py").touch()
    (project_root / ".env").write_text(
        "SUPPORTSPHERE_TEST_SETTING=loaded-from-project-env\n",
        encoding="utf-8",
    )
    working_directory = tmp_path / "different-working-directory"
    working_directory.mkdir()
    monkeypatch.chdir(working_directory)
    monkeypatch.setattr(main, "__file__", str(backend_dir / "main.py"))
    monkeypatch.delenv("SUPPORTSPHERE_TEST_SETTING", raising=False)

    initialized_with: list[str | None] = []

    class CapturingSupportAgent:
        def __init__(self, repository) -> None:
            del repository
            initialized_with.append(os.getenv("SUPPORTSPHERE_TEST_SETTING"))

    monkeypatch.setattr(main, "SupportAgent", CapturingSupportAgent)
    main._create_default_app()

    assert initialized_with == ["loaded-from-project-env"]


def test_health_and_swagger_docs(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_frontend_pages_and_assets_are_served(client: TestClient) -> None:
    landing = client.get("/")
    chat_page = client.get("/chat")
    dashboard_page = client.get("/dashboard")
    admin_page = client.get("/admin")
    script = client.get("/static/script.js")
    stylesheet = client.get("/static/style.css")

    assert landing.status_code == 200
    assert "SupportSphere" in landing.text
    assert chat_page.status_code == 200
    assert 'data-page="chat"' in chat_page.text
    assert dashboard_page.status_code == 200
    assert 'data-page="dashboard"' in dashboard_page.text
    assert admin_page.status_code == 200
    assert "not yet available" in admin_page.text.lower()
    assert script.status_code == 200
    assert "application/json" not in script.headers["content-type"]
    assert stylesheet.status_code == 200
    assert "text/css" in stylesheet.headers["content-type"]


def test_chat_uses_the_agent_and_returns_a_conversation_id() -> None:
    conversation_id = UUID("00000000-0000-0000-0000-000000000123")
    client = TestClient(
        create_app(
            InMemoryTicketRepository(),
            FakeSupportAgent(),
        )
    )
    response = client.post(
        "/api/chat",
        json={
            "message": "I need help with my order",
            "customer_name": "Ari",
            "conversation_id": str(conversation_id),
        },
    )

    assert response.status_code == 200
    assert response.json()["reply"] == "Handled I need help with my order for Ari."
    assert response.json()["conversation_id"] == str(conversation_id)
    assert "conversation_id" in response.json()["suggested_action"]


def test_chat_reports_missing_gemini_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client = TestClient(create_app(InMemoryTicketRepository()))

    response = client.post("/api/chat", json={"message": "Hello"})

    assert response.status_code == 503
    assert "GOOGLE_API_KEY" in response.json()["detail"]


def test_chat_reports_agent_provider_failure() -> None:
    class BrokenSupportAgent:
        async def respond(
            self,
            message: str,
            conversation_id: UUID,
            customer_name: str | None = None,
        ) -> str:
            raise AgentExecutionError("provider unavailable")

    client = TestClient(
        create_app(InMemoryTicketRepository(), BrokenSupportAgent())
    )

    response = client.post("/api/chat", json={"message": "Hello"})

    assert response.status_code == 502
    assert response.json()["detail"] == "The support agent is temporarily unavailable."


@pytest.mark.parametrize(
    "payload",
    [
        {"message": "   "},
        {"message": "help", "unexpected": True},
        {"message": "x" * 5001},
    ],
)
def test_chat_rejects_invalid_requests(client: TestClient, payload: dict[str, object]) -> None:
    response = client.post("/api/chat", json=payload)

    assert response.status_code == 422
    assert all("input" not in error for error in response.json()["detail"])


def test_invalid_ticket_email_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/tickets",
        json={
            "subject": "Login issue",
            "message": "I cannot sign in.",
            "customer_email": "not-an-email",
        },
    )

    assert response.status_code == 422


def test_cors_allows_configured_origin_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORTSPHERE_CORS_ORIGINS", "https://support.example.com")
    client = TestClient(create_app())

    allowed = client.options(
        "/api/tickets",
        headers={
            "Origin": "https://support.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    denied = client.options(
        "/api/tickets",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert allowed.headers["access-control-allow-origin"] == "https://support.example.com"
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize(
    "origin",
    ["*", "https://support.example.com/api", "http://:8080"],
)
def test_unsafe_cors_configuration_is_rejected(
    monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    monkeypatch.setenv("SUPPORTSPHERE_CORS_ORIGINS", origin)

    with pytest.raises(ValueError, match="explicit HTTP"):
        create_app()


def test_unexpected_error_returns_generic_response() -> None:
    class BrokenRepository(InMemoryTicketRepository):
        def list(self, *, status, limit, offset):
            raise RuntimeError("internal detail")

    client = TestClient(create_app(BrokenRepository()), raise_server_exceptions=False)
    response = client.get("/api/tickets")

    assert response.status_code == 500
    assert response.json() == {"detail": "An unexpected server error occurred."}
    assert "internal detail" not in response.text
