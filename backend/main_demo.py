"""
Demo entrypoint: patches the db layer to use the local SQLite file,
then mounts the same FastAPI application as main.py.

Start with:
    cd eventscope/backend
    uvicorn main_demo:app --port 8000 --reload
"""
import os

# Must happen BEFORE any db.postgres import
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_eventscope.db")
os.environ["POSTGRES_URL"] = f"sqlite:///{_DB_PATH}"
os.environ.setdefault("MONGO_URL", "")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import db.postgres as pg_mod

_engine = create_engine(
    f"sqlite:///{_DB_PATH}",
    connect_args={"check_same_thread": False},
    echo=False,
)
pg_mod.engine = _engine
pg_mod.SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False)

from db.postgres import Base
Base.metadata.create_all(bind=_engine)

# Now import the real FastAPI app (all routers pick up pg_mod.SessionLocal)
from main import app  # noqa: F401 — re-exported for uvicorn
