# ContractLens

ContractLens is a contract intelligence application for reviewing agreements, tracking
risks and renewals, and managing recommendations through approval workflows. It
combines a Next.js web app with FastAPI services, a PostgreSQL database, and a
LangGraph-based analysis pipeline.

## What it does

- Upload, review, search, and scan contracts.
- Extract clauses and surface risk and potential financial exposure.
- Create decisions and route higher-impact recommendations for human approval.
- Track actions, renewals, vendors, notifications, analytics, and audit history.
- Chat about contract and procurement data.
- Configure team members, organization settings, webhooks, and MCP connections.

The analysis workflow uses Groq-powered language models and LangGraph. Approval
rules are configured separately from model output; the default approval
threshold is USD 5,000. Mock MCP connections are enabled by default. Live
integrations and model use require appropriate credentials and configuration.

## Architecture

```text
Next.js web app
      |
      v
FastAPI API gateway ------ PostgreSQL + pgvector
      |                    Redis (jobs)
      +---- Agent service (LangGraph, Groq, MCP)
      +---- Ingestion service (document parsing, scheduled scans)
```

### Technology

- **Frontend:** Next.js 16, React 19, JavaScript, Tailwind CSS 4
- **Backend:** Python 3.11, FastAPI, SQLAlchemy, Alembic
- **Data and jobs:** PostgreSQL with pgvector, Redis
- **AI and integrations:** LangGraph, LangChain, Groq, MCP

## Run locally

### Prerequisites

- Python 3.11
- Node.js compatible with Next.js 16
- Docker Desktop (for PostgreSQL and Redis)
- A Groq API key for AI-powered scans and chat

### 1. Start the database and Redis

From the repository root:

```powershell
docker compose up -d db redis
```

The Compose file uses local development credentials for these containers. Do
not reuse them outside a local development environment.

### 2. Configure and start the backend

Create the backend environment file:

```powershell
Copy-Item backend\.env.example backend\.env
```

Edit `backend\.env` and set `GROQ_API_KEY`, a unique `SECRET_KEY`, and a valid
Fernet `ENCRYPTION_KEY`. Generate keys with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Then install dependencies and run migrations:

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
alembic upgrade head
```

Start each backend service in its own terminal, with the virtual environment
activated and the working directory set to `backend`:

```powershell
uvicorn app.main:app --reload --port 8000
```

```powershell
uvicorn services.agent_service.main:app --reload --port 8001
```

```powershell
uvicorn services.ingestion_service.main:app --reload --port 8002
```

### 3. Start the frontend

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

The frontend uses `http://localhost:8000` as its default API URL. To change it,
set `NEXT_PUBLIC_API_URL` in the frontend environment before starting the dev
server.

Open:

- Web app: <http://localhost:3000>
- API docs: <http://localhost:8000/docs>
- Agent service docs: <http://localhost:8001/docs>
- Ingestion service docs: <http://localhost:8002/docs>

The API and supporting services expose `/health` endpoints.

### Docker Compose

`docker-compose.yml` can start the API, agent, ingestion, PostgreSQL, and Redis
together:

```powershell
docker compose up --build
```

The Compose file does not automatically load `backend/.env`; provide the
required secrets and service settings to the containers before using features
that need them. Run the frontend separately using the steps above.

## Configuration

Backend settings are read from environment variables and `backend/.env`.
`backend/.env.example` documents the available options, including:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string |
| `REDIS_URL` | Redis connection string |
| `GROQ_API_KEY` | Groq credentials for model-backed features |
| `GROQ_MODEL` | Model identifier; defaults to `qwen/qwen3.8-27b` |
| `SECRET_KEY` | Signing key for authentication tokens |
| `ENCRYPTION_KEY` | Fernet key for encrypting stored MCP credentials |
| `APPROVAL_THRESHOLD_USD` | Default financial approval threshold |
| `LLM_CONFIDENCE_THRESHOLD` | Confidence threshold for manual review |
| `MOCK_MCP` | Use mock MCP connections when set to `true` |
| `FRONTEND_URL` | Frontend origin allowed by the API |

Never commit `.env` files, API keys, or production credentials.

## Tests and checks

Backend tests:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest tests/ -v
```

Frontend lint and production build:

```powershell
cd frontend
npm run lint
npm run build
```

## Repository layout

```text
backend/
  app/                 API routes, data models, analysis workflow, integrations
  services/            Agent and ingestion FastAPI services
  alembic/             Database migrations
  tests/               Backend tests
frontend/
  src/app/             Next.js pages
  src/components/      Shared UI components
  src/lib/              API client and utilities
mcp_servers/            Local mock MCP servers
docs/                   Product and system design documents
data/                   Sample contract data
```

For additional command examples, see [`COMMANDS.md`](COMMANDS.md). Deployment
notes are in [`deployment_guide.md`](deployment_guide.md).
