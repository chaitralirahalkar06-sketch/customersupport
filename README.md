# SupportSphere

SupportSphere provides a Gemini-powered Google ADK support agent through a
FastAPI backend, alongside the project's initial frontend and deployment
scaffolding.

## Backend setup

Use Python 3.11 or later and configure a Gemini API key:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
export GOOGLE_API_KEY="replace-with-your-gemini-api-key"
uvicorn backend.main:app --reload
```

`GEMINI_API_KEY` is also accepted as an alternative environment variable.
`GEMINI_MODEL` optionally selects the Gemini model and defaults to
`gemini-3.5-flash`. `GOOGLE_GENAI_USE_ENTERPRISE` defaults to `FALSE` so the
agent uses the Gemini Developer API with the configured API key.

The API is available at `http://127.0.0.1:8000`. Interactive Swagger
documentation is at `/docs`; the OpenAPI schema is at `/openapi.json`.

## API endpoints

- `GET /health` - application health check
- `POST /api/chat` - run the AI support agent; return its `conversation_id` in
  later requests to continue the conversation
- `POST /api/tickets` - create a support ticket
- `GET /api/tickets` - list tickets; supports `status`, `limit`, and `offset`
- `GET /api/tickets/{ticket_id}` - retrieve a ticket
- `PUT /api/tickets/{ticket_id}` - update ticket details or status
- `POST /api/tickets/{ticket_id}/escalate` - escalate a ticket

Run the automated API tests from the repository root:

```bash
python -m pytest
```

## Local storage and configuration

Tickets are held in a thread-safe in-memory repository. Data is lost when the
process restarts, and multiple application workers do not share data. The
repository protocol is the seam for a future DynamoDB implementation; DynamoDB
is not connected by this local backend.

The ADK conversation service also keeps sessions in memory and loses them when
the process restarts. The agent searches a built-in FAQ and uses repository-
backed tools for ticket creation, lookup, updates, priority classification, and
human escalation. Ticket tools return success only after the repository
confirms each operation.

`SUPPORTSPHERE_CORS_ORIGINS` is a comma-separated list of explicit HTTP(S)
origins. It defaults to localhost development origins and rejects wildcards.
Set it to the frontend's exact origin when deploying. `LOG_LEVEL` controls
application logging and defaults to `INFO`.

Never commit `.env` files or credentials. `.env.example` contains placeholders.
This API does not yet implement authentication or authorization and should not
be exposed publicly until those controls are added.

## Repository layout

- `backend/` - FastAPI application, route modules, schemas, and data access
- `frontend/` - initial customer and administration pages
- `tests/` - automated API tests
- `docs/` - architecture notes
- `scripts/` - project scripts
