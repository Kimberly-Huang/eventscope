"""EventScope FastAPI application."""
import os
from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

from db.postgres import create_tables
from api.companies import router as companies_router
from api.events import router as events_router
from api.dashboard import router as dashboard_router

app = FastAPI(
    title="EventScope API",
    description="Financial Event Intelligence Platform",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(companies_router)
app.include_router(events_router)
app.include_router(dashboard_router)


@app.on_event("startup")
def startup():
    create_tables()


@app.get("/health")
def health():
    return {"status": "ok"}


class PipelineRequest(BaseModel):
    ticker: str
    name: Optional[str] = None
    sector: Optional[str] = None
    run_market: bool = True
    run_cleaner: bool = True


def _run_pipeline(ticker: str, name: str, sector: str, run_market: bool, run_cleaner: bool):
    from pipelines.sec_ingest import ingest_ticker, upsert_company
    from db.postgres import SessionLocal
    db = SessionLocal()
    try:
        from pipelines.sec_ingest import lookup_cik
        cik = lookup_cik(ticker)
        company = upsert_company(db, ticker, name or ticker, cik or "", sector or "")
        ingest_ticker(ticker, name or ticker, sector or "", db)
        if run_market:
            from pipelines.market_data import ingest_market_data
            ingest_market_data(ticker, company.id, db)
        if run_cleaner:
            from pipelines.cleaner import run as run_cleaner_fn
            run_cleaner_fn(limit=20)
    finally:
        db.close()


@app.post("/pipeline/run")
def trigger_pipeline(req: PipelineRequest, background_tasks: BackgroundTasks):
    """Trigger ingestion pipeline for a given ticker (runs in background)."""
    background_tasks.add_task(
        _run_pipeline,
        req.ticker.upper(),
        req.name,
        req.sector,
        req.run_market,
        req.run_cleaner,
    )
    return {"status": "started", "ticker": req.ticker.upper()}
