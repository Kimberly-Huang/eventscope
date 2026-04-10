# EventScope — Financial Event Intelligence Platform

A B2B SaaS platform that ingests SEC filings and market data, links entities with AI, and surfaces financial event signals via a REST API and analytics dashboard.

## Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.12, FastAPI |
| Structured DB | PostgreSQL 16 (SQLAlchemy ORM) |
| Document Store | MongoDB 7 (PyMongo) |
| AI | Anthropic Claude API (`claude-sonnet-4-20250514`) |
| Market Data | yfinance |
| Frontend | Vanilla HTML/CSS/JS, Chart.js |
| Infra | Docker Compose |

---

## Quick start

### 1. Clone and configure

```bash
cp .env.example .env
# Edit .env and set your ANTHROPIC_API_KEY
```

### 2. Start infrastructure

```bash
docker compose up --build -d
```

Services:
- API: http://localhost:8000
- Frontend dashboard: http://localhost:3000
- API docs: http://localhost:8000/docs

### 3. Seed data (run once)

Open a shell into the api container:

```bash
docker compose exec api python pipelines/sec_ingest.py
docker compose exec api python pipelines/market_data.py
docker compose exec api python pipelines/cleaner.py
docker compose exec api python pipelines/entity_linker.py
```

Or trigger via the API:

```bash
curl -X POST http://localhost:8000/pipeline/run \
  -H 'Content-Type: application/json' \
  -d '{"ticker":"AAPL","name":"Apple Inc.","run_market":true,"run_cleaner":true}'
```

---

## Running locally (without Docker)

```bash
cd backend
pip install -r requirements.txt

# Requires running postgres + mongo on localhost
export ANTHROPIC_API_KEY=sk-ant-...
uvicorn main:app --reload
```

Then open `frontend/index.html` in your browser (or serve with `npx serve frontend`).

---

## API reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/companies` | List all tracked companies |
| GET | `/companies/{ticker}` | Company details |
| GET | `/companies/{ticker}/filings` | Filings list |
| GET | `/companies/{ticker}/events` | Events for a company |
| GET | `/companies/{ticker}/market` | Price history |
| GET | `/events` | Cross-company event feed (filterable) |
| GET | `/events/types` | Distinct event types |
| GET | `/dashboard` | Aggregate statistics |
| POST | `/pipeline/run` | Trigger ingestion for a ticker |

---

## Data pipelines

```
sec_ingest.py     →  Downloads 10-K / 10-Q / 8-K from SEC EDGAR
                      Stores raw text in MongoDB, metadata in PostgreSQL

market_data.py    →  Pulls 5-year OHLCV via yfinance

cleaner.py        →  Claude API extracts structured events + filing summaries

entity_linker.py  →  Claude API resolves entity name variants to canonical IDs
```

---

## Seed companies

AAPL, MSFT, TSLA, NVDA, AMZN — up to 10 filings per form type (10-K/10-Q/8-K).

---

## Architecture

```
Browser → nginx:3000 → FastAPI:8000
                          ├── PostgreSQL (companies, filings, events, market_data, entity_links)
                          └── MongoDB    (raw filing text)

Pipelines (run once / on demand):
  EDGAR API → sec_ingest.py → PostgreSQL + MongoDB
  yfinance  → market_data.py → PostgreSQL
  Claude    → cleaner.py    → PostgreSQL (events, summaries)
  Claude    → entity_linker.py → PostgreSQL (entity_links)
```
