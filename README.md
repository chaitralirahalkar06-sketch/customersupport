# customersupport

## SupportSphere

SupportSphere is a planned AI-powered customer support agent. This repository
contains the initial project scaffold; application behavior and deployment
automation will be implemented in later stages.

### Planned stack

- Python, FastAPI, and Google ADK with the Gemini API
- HTML, CSS, and JavaScript
- AWS DynamoDB for support data
- Docker, AWS ECR, AWS EC2, and Jenkins for deployment

### Repository layout

- `backend/` - API, agent, data access, routes, and request/response models
- `frontend/` - initial customer and administration page placeholders
- `tests/` - test-suite placeholders
- `docs/` - architecture notes
- `scripts/` - project scripts

### Local setup

1. Create and activate a Python virtual environment.
2. Install backend dependencies with `python -m pip install -r backend/requirements.txt`.
3. Copy `.env.example` to `.env` and set values locally. Never commit `.env` or
   put credentials in source control.

The scaffold does not yet include a runnable API, frontend behavior, cloud
resources, or a deployable CI/CD pipeline.
