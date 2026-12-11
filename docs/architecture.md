# SupportSphere architecture

The backend provides a FastAPI API with a Google ADK customer-support agent
using Gemini. FastAPI serves the customer-facing HTML pages and static assets
from the repository's `frontend/` directory. Browser requests use relative,
same-origin `/api` paths for chat and ticket operations, avoiding a separate
frontend service for local use. The agent's tools call the same configured
ticket repository used by the API. `TicketRepository` is the persistence
boundary implemented by either the default in-memory repository or an optional
DynamoDB repository.

```text
Browser frontend (FastAPI HTML + /static assets)
      |
      v
FastAPI backend (/api) ---- Google ADK agent ---- Gemini API
      |
      v
TicketRepository (in-memory by default | DynamoDB when configured)
      |
      +---- existing DynamoDB table (optional)

Jenkins -> Docker image -> AWS ECR -> AWS EC2
```

The local backend does not create cloud resources or deploy an application.
Gemini is configured through `GOOGLE_API_KEY` (or `GEMINI_API_KEY`), and the
ADK conversation sessions are in memory and are lost on process restart.
Tickets are in memory by default; when the DynamoDB adapter is explicitly
selected, ticket persistence is handled by the configured table. The in-memory
repository is not shared across workers. Network boundaries, authentication,
authorization, and operational requirements must be defined before deployment.

Set `SUPPORTSPHERE_DATABASE=dynamodb` to select the DynamoDB adapter; the
default is `memory`. DynamoDB mode requires `AWS_REGION` and
`DYNAMODB_TABLE_NAME`, and uses the standard AWS credential provider chain.
The existing table must have a string partition key named `id`; the
application does not provision tables or claim a connection before an
operation is made against the configured table. The resource is constructed
lazily, so application import and test initialization do not contact AWS.

Ticket items store UUIDs as strings, enum values as their existing strings,
and datetimes as ISO 8601 strings; nullable ticket fields are stored as DynamoDB
NULL values. List operations scan the entire table page by page, use DynamoDB
status filtering, and accumulate matching tickets in application memory before
sorting and applying offset/limit. Since filtering occurs after reading items,
each list request reads the full table regardless of page size. The
`ConsistentRead=True` setting consumes twice the read capacity of an
eventually-consistent read. This preserves totals and ordering for the
repository contract, but costs a full table scan for each list request and does
not provide a cross-page snapshot during concurrent writes.

The customer chat retains its conversation ID in browser `sessionStorage`.
Ticket listing and detail views use the existing `/api/tickets` endpoints.
The `/admin` page is an unavailable placeholder; no administrative interface
or authentication is implemented.
