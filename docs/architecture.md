# SupportSphere architecture

The backend provides a FastAPI API with a Google ADK customer-support agent
using Gemini. The agent's tools call the same process-local ticket repository
used by the API. `TicketRepository` is the persistence boundary for a future
DynamoDB adapter.

```text
Browser frontend
      |
      v
FastAPI backend ---- Google ADK agent ---- Gemini API
      |
      v
TicketRepository (in-memory)
      |
      +---- future DynamoDB adapter

Jenkins -> Docker image -> AWS ECR -> AWS EC2
```

The local backend does not create cloud resources or deploy an application.
Gemini is configured through `GOOGLE_API_KEY` (or `GEMINI_API_KEY`), and the
ADK conversation sessions and tickets are in memory. Both are lost on process
restart and are not shared across workers. Network boundaries, authentication,
authorization, table design, and operational requirements must be defined
before deployment.
