"""/companies endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from datetime import date, datetime

from db.postgres import get_db, Company, Filing, Event, MarketData

router = APIRouter(prefix="/companies", tags=["companies"])


class CompanyOut(BaseModel):
    id: int
    ticker: str
    name: str
    cik: Optional[str]
    sector: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class FilingOut(BaseModel):
    id: int
    form_type: str
    filed_at: Optional[datetime]
    period: Optional[str]
    accession_number: Optional[str]
    summary: Optional[str]

    class Config:
        from_attributes = True


class EventOut(BaseModel):
    id: int
    event_type: str
    signal_date: Optional[date]
    description: Optional[str]
    severity: Optional[str]
    filing_id: Optional[int]

    class Config:
        from_attributes = True


class MarketDataOut(BaseModel):
    date: date
    open: Optional[float]
    close: Optional[float]
    high: Optional[float]
    low: Optional[float]
    volume: Optional[float]

    class Config:
        from_attributes = True


@router.get("/", response_model=list[CompanyOut])
def list_companies(db: Session = Depends(get_db)):
    return db.query(Company).order_by(Company.ticker).all()


@router.get("/{ticker}", response_model=CompanyOut)
def get_company(ticker: str, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.ticker == ticker.upper()).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    return company


@router.get("/{ticker}/filings", response_model=list[FilingOut])
def get_filings(ticker: str, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.ticker == ticker.upper()).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    return (
        db.query(Filing)
        .filter(Filing.company_id == company.id)
        .order_by(Filing.filed_at.desc())
        .all()
    )


@router.get("/{ticker}/events", response_model=list[EventOut])
def get_events(
    ticker: str,
    event_type: Optional[str] = None,
    severity: Optional[str] = None,
    db: Session = Depends(get_db),
):
    company = db.query(Company).filter(Company.ticker == ticker.upper()).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    q = db.query(Event).filter(Event.company_id == company.id)
    if event_type:
        q = q.filter(Event.event_type == event_type)
    if severity:
        q = q.filter(Event.severity == severity)
    return q.order_by(Event.signal_date.desc()).all()


@router.get("/{ticker}/market", response_model=list[MarketDataOut])
def get_market(
    ticker: str,
    start: Optional[date] = None,
    end: Optional[date] = None,
    db: Session = Depends(get_db),
):
    company = db.query(Company).filter(Company.ticker == ticker.upper()).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    q = db.query(MarketData).filter(MarketData.company_id == company.id)
    if start:
        q = q.filter(MarketData.date >= start)
    if end:
        q = q.filter(MarketData.date <= end)
    return q.order_by(MarketData.date.asc()).all()
