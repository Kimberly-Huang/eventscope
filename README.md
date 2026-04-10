# EventScope — Financial Event Intelligence Platform

A B2B SaaS platform that ingests 65,000+ SEC filings and multi-year market data, links entities, and surfaces structured financial event signals via a REST API and analytics dashboard.

---

## Dashboard preview

![EventScope dashboard — metric cards, price+events timeline, event feed](docs/screenshot-dashboard.png)
*Metric cards · Price & Event Timeline with overlaid signals · Events by Type · Filterable event feed*

![EventScope event timeline — NVDA price with revenue beat markers](docs/screenshot-timeline.png)
*NVDA 5-year price chart with revenue beat events (blue) and restructuring (amber) overlaid*

> **To add real screenshots:** run `docker compose up`, open `http://localhost:3000`, and drop PNGs into `docs/`.

---

## Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.12, FastAPI |
| Structured DB | PostgreSQL 16 (SQLAlchemy ORM) |
| Document Store | MongoDB 7 (PyMongo) |
| AI | Anthropic Claude API — optional; rule-based fallback included |
| Market Data | yfinance (5-year OHLCV) |
| Frontend | Vanilla HTML/CSS/JS, Chart.js 4 |
| Infra | Docker Compose · Railway |

---

## Local development

### Prerequisites
- Docker Desktop (for full stack) **or** Python 3.12 + local Postgres + Mongo

### Docker Compose (recommended)

```bash
git clone https://github.com/YOUR_USERNAME/eventscope.git
cd eventscope

cp .env.example .env
# Edit .env — add ANTHROPIC_API_KEY if you want AI pipelines

docker compose up --build -d
```

Services start at:
- **Frontend:** http://localhost:3000
- **API:** http://localhost:8000
- **API docs:** http://localhost:8000/docs

### Seed data (run once after first boot)

```bash
docker compose exec api python pipelines/sec_ingest.py    # ~138 SEC filings
docker compose exec api python pipelines/market_data.py  # 5-year OHLCV
docker compose exec api python pipelines/cleaner.py      # extract events
```

Or trigger via the API:

```bash
curl -X POST http://localhost:8000/pipeline/run \
  -H 'Content-Type: application/json' \
  -d '{"ticker":"AAPL","name":"Apple Inc.","run_market":true,"run_cleaner":true}'
```

### Without Docker (SQLite demo)

```bash
cd backend
pip install -r requirements.txt

python demo_ingest.py      # SEC filings → SQLite
python demo_market.py      # OHLCV → SQLite
python demo_seed_events.py # events → SQLite

# Start API against SQLite
uvicorn main_demo:app --port 8000 --reload &

# Serve frontend
cd ../frontend && python3 -m http.server 3000
```

---

## Deploy to Railway

Railway runs each service in its own container and provides managed PostgreSQL and MongoDB. The setup takes about 10 minutes.

### Architecture on Railway

```
Browser
  │
  ▼
┌─────────────────────────────┐
│  frontend service (nginx)   │  https://eventscope-frontend.up.railway.app
│  • serves index.html/CSS/JS │
│  • proxies /api/* → API     │
└──────────────┬──────────────┘
               │ /api/* (internal Railway network)
               ▼
┌─────────────────────────────┐
│  api service (FastAPI)      │  https://eventscope-api.up.railway.app
│  • REST endpoints           │
│  • pipeline triggers        │
└──────┬────────────┬─────────┘
       │            │
       ▼            ▼
 PostgreSQL       MongoDB
 (Railway plugin) (Railway plugin)
```

### Step-by-step

#### 1. Create a Railway project

Go to [railway.app](https://railway.app) → **New Project** → **Empty Project**.

#### 2. Add database plugins

In the project dashboard:
- Click **+ New** → **Database** → **PostgreSQL**
- Click **+ New** → **Database** → **MongoDB**

Railway auto-injects `DATABASE_URL` and `MONGO_URL` (or similar) into services — verify the variable names in the plugin's **Variables** tab.

#### 3. Deploy the API service

Click **+ New** → **GitHub Repo** → select `eventscope`.

In the service settings:
| Setting | Value |
|---------|-------|
| Root directory | *(leave blank — repo root)* |
| Dockerfile path | `backend/Dockerfile` |
| Start command | `uvicorn main:app --host 0.0.0.0 --port $PORT` |

Add environment variables:

```
POSTGRES_URL    = <paste value from PostgreSQL plugin Variables tab>
MONGO_URL       = <paste value from MongoDB plugin Variables tab>
ANTHROPIC_API_KEY = sk-ant-...   # optional
```

Railway health-checks `/health` (configured in `railway.toml`).

#### 4. Deploy the frontend service

Click **+ New** → **GitHub Repo** → select `eventscope` again (same repo, second service).

In the service settings:
| Setting | Value |
|---------|-------|
| Root directory | `frontend` |
| Dockerfile path | `Dockerfile` |

Add environment variable:

```
API_URL = https://eventscope-api.up.railway.app   # internal URL of your api service
```

> **Tip:** Use the Railway private network URL (e.g. `http://api.railway.internal:8000`) for zero-latency internal routing instead of the public URL.

#### 5. Seed data on Railway

```bash
# Install Railway CLI
npm install -g @railway/cli
railway login

# Run pipelines inside the api container
railway run --service api python pipelines/sec_ingest.py
railway run --service api python pipelines/market_data.py
railway run --service api python pipelines/cleaner.py
```

Or hit the pipeline endpoint from anywhere:

```bash
curl -X POST https://eventscope-api.up.railway.app/pipeline/run \
  -H 'Content-Type: application/json' \
  -d '{"ticker":"AAPL","run_market":true,"run_cleaner":true}'
```

#### 6. Open the dashboard

`https://eventscope-frontend.up.railway.app`

---

## API reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Liveness check |
| `GET` | `/companies` | List all tracked companies |
| `GET` | `/companies/{ticker}` | Company details |
| `GET` | `/companies/{ticker}/filings` | Filing history |
| `GET` | `/companies/{ticker}/events` | Events for a company |
| `GET` | `/companies/{ticker}/market?start=&end=` | Price history (OHLCV) |
| `GET` | `/events?event_type=&severity=&start=&end=` | Cross-company event feed |
| `GET` | `/events/types` | Distinct event types |
| `GET` | `/dashboard` | Aggregate stats + recent signals |
| `POST` | `/pipeline/run` | Trigger ingestion for a ticker |

Interactive docs: **http://localhost:8000/docs**

---

## Data pipelines

```
sec_ingest.py     →  Downloads 10-K / 10-Q / 8-K from SEC EDGAR
                      Stores raw text in MongoDB, metadata in PostgreSQL

market_data.py    →  Pulls 5-year daily OHLCV via yfinance

cleaner.py        →  Rule-based keyword extraction (17 event types, 4 severity levels)
                      Optional: swap for Claude AI extraction via ClaudeService

entity_linker.py  →  AI entity resolution (requires ANTHROPIC_API_KEY)
```

### Event types detected

| Type | Severity | Trigger keywords |
|------|----------|-----------------|
| `restatement` | critical | "restat", "material weakness", "prior period adjustment" |
| `regulatory_action` | critical | "sec investigation", "subpoena", "grand jury" |
| `ceo_change` | high | "chief executive officer" + resign/appoint/depart |
| `cfo_change` | high | "chief financial officer" + resign/appoint/depart |
| `acquisition_announced` | high | "acquisition", "merger", "definitive agreement" |
| `restructuring` | high | "workforce reduction", "layoff", "impairment charge" |
| `guidance_lowered` | high | "lowers guidance", "withdrew guidance" |
| `revenue_miss` | high | "missed", "fell short", "below expectations" |
| `executive_change` | medium | COO/CTO/CRO + resign/appoint |
| `guidance_raised` | medium | "raises guidance", "raised its outlook" |
| `revenue_beat` | medium | "exceeded", "record revenue", "beat estimates" |
| `debt_issuance` | medium | "senior notes", "credit facility", "term loan" |
| `lawsuit_filed` | medium | "filed suit", "class action", "alleges" |
| `dividend_change` | low | "quarterly dividend", "dividend increase" |
| `share_buyback` | low | "share repurchase", "buyback program" |
| `product_launch` | low | "new product", "launched", "general availability" |
| `partnership_announced` | low | "strategic alliance", "joint venture", "mou" |

---

## Project structure

```
eventscope/
├── backend/
│   ├── main.py                    FastAPI app
│   ├── main_demo.py               SQLite demo entrypoint
│   ├── services/
│   │   └── claude_service.py      Centralized Claude API client
│   ├── db/
│   │   ├── postgres.py            SQLAlchemy models (5 tables)
│   │   └── mongo.py               PyMongo client
│   ├── pipelines/
│   │   ├── sec_ingest.py          EDGAR → Postgres + MongoDB
│   │   ├── market_data.py         yfinance → Postgres
│   │   ├── cleaner.py             Rule-based event extraction
│   │   └── entity_linker.py       AI entity resolution
│   ├── api/
│   │   ├── companies.py           /companies endpoints
│   │   ├── events.py              /events endpoints
│   │   └── dashboard.py           /dashboard endpoint
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── index.html                 Dashboard shell
│   ├── app.js                     Chart.js charts, event table, API calls
│   ├── style.css                  Dark theme, CSS Grid layout
│   ├── config.js                  Runtime API URL (envsubst template)
│   ├── nginx.template.conf        nginx config template
│   ├── Dockerfile                 nginx image with envsubst at startup
│   ├── docker-entrypoint.sh       Substitutes API_URL into config.js
│   └── railway.toml               Frontend Railway service config
├── docker-compose.yml             Full local stack
├── railway.toml                   API Railway service config
├── .env.example                   Required environment variables
└── README.md
```

---

## Environment variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | No | — | Enables AI event extraction + entity linking |
| `POSTGRES_URL` | Yes | — | PostgreSQL connection string |
| `MONGO_URL` | Yes | — | MongoDB connection string |
| `API_URL` | Frontend only | `http://localhost:8000` | Backend URL injected into frontend at deploy time |
| `POSTGRES_PASSWORD` | Docker only | `eventscope` | Postgres password for Docker Compose |
