"""PyMongo client for raw filing storage."""
import os
from pymongo import MongoClient
from pymongo.collection import Collection

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")

_client: MongoClient = None


def get_mongo_client() -> MongoClient:
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=5000)
    return _client


def get_filings_collection() -> Collection:
    client = get_mongo_client()
    db = client["eventscope"]
    return db["raw_filings"]


def store_raw_filing(ticker: str, form_type: str, accession: str, text: str, metadata: dict) -> str:
    """Store raw filing text in MongoDB. Returns inserted document id as string."""
    col = get_filings_collection()
    doc = {
        "ticker": ticker,
        "form_type": form_type,
        "accession": accession,
        "text": text,
        "metadata": metadata,
    }
    result = col.insert_one(doc)
    return str(result.inserted_id)


def get_raw_filing(mongo_id: str) -> dict | None:
    from bson import ObjectId
    col = get_filings_collection()
    return col.find_one({"_id": ObjectId(mongo_id)})
