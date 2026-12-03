# SupportSphere architecture

The backend currently provides a FastAPI API and a process-local ticket
repository. `TicketRepository` is the persistence boundary for a future
DynamoDB adapter. Chat currently acknowledges requests without an external AI
integration.

```text
Browser frontend
      |
      v
FastAPI backend ---- Google ADK agent ---- Gemini API
      |
      v
AWS DynamoDB

Jenkins -> Docker image -> AWS ECR -> AWS EC2
```

The local backend does not create cloud resources, configure credentials, or
deploy an application. In-memory tickets are lost on process restart and are
not shared across workers. Network boundaries, authentication, authorization,
table design, and operational requirements must be defined before deployment.
