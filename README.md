# SupportSphere

SupportSphere provides a Gemini-powered Google ADK support agent through a
FastAPI backend, with customer chat and ticket dashboard pages served by the
same application.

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

## Local frontend

Start the FastAPI application as shown above, then open
`http://127.0.0.1:8000/` for the landing page. Customer chat is at `/chat`,
the ticket dashboard is at `/dashboard`, and `/admin` is a clearly marked
unavailable placeholder. The application serves frontend assets from
`/static/`; the pages call the same-origin `/api` endpoints, so no separate
frontend server or CORS configuration is needed for local use.

The chat assistant requires a configured Gemini API key to respond. By
default, support tickets are held in memory and disappear when the backend
process restarts.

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

## Ticket storage and configuration

The default `SUPPORTSPHERE_DATABASE=memory` setting uses a thread-safe
in-memory repository. Data is lost when the process restarts, and multiple
application workers do not share data.

To select an existing DynamoDB table, set:

```bash
export SUPPORTSPHERE_DATABASE=dynamodb
export AWS_REGION=ap-southeast-2
export DYNAMODB_TABLE_NAME=supportsphere-tickets
```

The table must already exist and use a string partition key named `id`. The
application does not create or deploy AWS resources. Boto3 uses the standard
AWS credential provider chain (for example, an AWS profile or an attached
instance/task role); do not put credentials in the source tree. The DynamoDB
resource is created lazily on the first ticket operation, so importing the
application and running tests does not connect to AWS.

DynamoDB listing scans the entire table page by page. Status filtering is
applied by DynamoDB, but filtering does not avoid reading the scanned items.
The repository accumulates matching tickets in application memory, sorts
them, then applies `offset` and `limit`; therefore every list request reads the
full table, regardless of the requested page size. Scans use
`ConsistentRead=True`, which consumes twice the read capacity of an
eventually-consistent read. This preserves accurate totals and the repository
API, but can be costly for large tables. DynamoDB is not considered connected
or deployed until verified against the intended AWS table.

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
- `frontend/` - customer landing page, chat, ticket dashboard, and admin placeholder
- `tests/` - automated API tests
- `docs/` - architecture notes
- `scripts/` - project scripts
