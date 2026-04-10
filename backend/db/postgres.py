"""SQLAlchemy models and PostgreSQL connection."""
import os
from datetime import datetime, date
from sqlalchemy import (
    create_engine, Column, Integer, String, Float, Date,
    DateTime, ForeignKey, Text, Enum as SAEnum, UniqueConstraint
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

DATABASE_URL = os.getenv("POSTGRES_URL", "postgresql://eventscope:eventscope@localhost:5432/eventscope")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(10), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    cik = Column(String(20), unique=True, nullable=True)
    sector = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    filings = relationship("Filing", back_populates="company")
    events = relationship("Event", back_populates="company")
    market_data = relationship("MarketData", back_populates="company")


class Filing(Base):
    __tablename__ = "filings"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    form_type = Column(String(20), nullable=False)
    filed_at = Column(DateTime, nullable=True)
    period = Column(String(20), nullable=True)
    accession_number = Column(String(30), nullable=True, unique=True)
    raw_mongo_id = Column(String(50), nullable=True)
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    company = relationship("Company", back_populates="filings")
    events = relationship("Event", back_populates="filing")


class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    filing_id = Column(Integer, ForeignKey("filings.id"), nullable=True)
    event_type = Column(String(100), nullable=False)
    signal_date = Column(Date, nullable=True)
    description = Column(Text, nullable=True)
    severity = Column(SAEnum("low", "medium", "high", "critical", name="severity_enum"), default="medium")
    created_at = Column(DateTime, default=datetime.utcnow)

    company = relationship("Company", back_populates="events")
    filing = relationship("Filing", back_populates="events")


class MarketData(Base):
    __tablename__ = "market_data"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    date = Column(Date, nullable=False)
    open = Column(Float, nullable=True)
    close = Column(Float, nullable=True)
    high = Column(Float, nullable=True)
    low = Column(Float, nullable=True)
    volume = Column(Float, nullable=True)

    __table_args__ = (UniqueConstraint("company_id", "date", name="uq_market_company_date"),)

    company = relationship("Company", back_populates="market_data")


class EntityLink(Base):
    __tablename__ = "entity_links"

    id = Column(Integer, primary_key=True, index=True)
    source_name = Column(String(500), nullable=False)
    canonical_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    confidence = Column(Float, nullable=True)
    method = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("source_name", name="uq_entity_source_name"),)


def create_tables():
    Base.metadata.create_all(bind=engine)
    print("PostgreSQL tables created.")
