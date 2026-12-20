# ContractLens — Step-by-Step Terminal Commands

---

## Option A: Run Everything with Docker (Recommended)

### 1. Create Backend Environment File
```powershell
Copy-Item backend\.env.example backend\.env
```

### 2. Generate Encryption Key (paste into `backend\.env` as `ENCRYPTION_KEY`)
```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 3. Start PostgreSQL, Redis, API Gateway, Agent Service & Ingestion Service
```powershell
docker compose up -d --build
```

### 4. Run Database Migrations
```powershell
docker compose exec api_gateway alembic upgrade head
```
(If tables already exist from app startup:)
```powershell
docker compose exec api_gateway alembic stamp head
```

### 5. Seed Mock SQLite Usage Data (optional, from project root)
```powershell
python scripts/seed_sqlite.py
```

### 6. Start Frontend (in a new terminal)
```powershell
cd frontend
npm install
npm run dev
```

### 7. Stop Docker Services
```powershell
docker compose down
```

---

## Option B: Run Manually Without Docker for Backend Services

### 1. Start PostgreSQL & Redis
```powershell
docker compose up -d db redis
```

### 2. Create Backend Environment File
```powershell
Copy-Item backend\.env.example backend\.env
```

### 3. Generate Encryption Key (add to `backend\.env`)
```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 4. Setup Python Virtual Environment & Install Dependencies
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 5. Run Database Migrations
```powershell
alembic upgrade head
```

### 6. Seed Mock SQLite Usage Data (from project root)
```powershell
cd ..
python scripts/seed_sqlite.py
```

### 7. Start API Gateway (Terminal 1)
```powershell
cd backend
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

### 8. Start Agent Service (Terminal 2)
```powershell
cd backend
.\venv\Scripts\Activate.ps1
uvicorn services.agent_service.main:app --reload --port 8001
```

### 9. Start Ingestion Service (Terminal 3)
```powershell
cd backend
.\venv\Scripts\Activate.ps1
uvicorn services.ingestion_service.main:app --reload --port 8002
```

### 10. Start Frontend (Terminal 4)
```powershell
cd frontend
npm install
npm run dev
```

---

## Testing & Verification Commands

### Backend Unit Tests
```powershell
cd backend
pytest tests/ -v --tb=short
```

### Test MCP SQLite Client (from project root)
```powershell
python scripts/test_mcp_client.py
```

### Frontend Type Check, Lint & Build
```powershell
cd frontend
npx tsc --noEmit
npm run lint
npm run build
```

---

## Production & Utility Commands

### Run Production Docker Compose
```powershell
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

### View Docker Logs
```powershell
docker compose logs -f
```

### Start Frontend in Production Mode
```powershell
cd frontend
npm run build
npm run start
```

### Run Mock MCP Servers Standalone (optional, from project root)
```powershell
python mcp_servers/sqlite_server.py
python mcp_servers/mock_drive.py
python mcp_servers/mock_slack.py
```

### URLs
- Frontend: `http://localhost:3000`
- API Gateway Swagger: `http://localhost:8000/docs`
- Agent Service Swagger: `http://localhost:8001/docs`
- Ingestion Service Swagger: `http://localhost:8002/docs`
