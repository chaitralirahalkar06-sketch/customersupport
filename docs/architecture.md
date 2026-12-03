# SupportSphere architecture

This document records the intended high-level shape of the project. It is not
an implementation specification for the deployment stage.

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

The initial scaffold does not create cloud resources, configure credentials, or
deploy an application. Network boundaries, authentication, authorization,
table design, and operational requirements must be defined before deployment.
