import os
from typing import Optional

from pymongo import MongoClient
from pinecone import Pinecone
from pinecone.exceptions import NotFoundException
from google import genai

from app.settings import settings

TESTING = os.getenv("TESTING") == "1"

mongo_client = None
mongo_db = None
_pinecone_index: Optional[object] = None
gemini_client = None

if not TESTING:
    # Mongo
    mongo_client = MongoClient(settings.MONGODB_URI)
    mongo_db = mongo_client[settings.MONGODB_DB_NAME]

    # Pinecone
    pc = Pinecone(api_key=settings.PINECONE_API_KEY)
    try:
        _pinecone_index = pc.Index(settings.PINECONE_INDEX)
    except NotFoundException:
        _pinecone_index = None

    # Gemini client (Developer API)
    gemini_client = genai.Client(api_key=settings.GEMINI_API_KEY)


def get_pinecone_index():
    if _pinecone_index is None:
        raise RuntimeError(
            f"Pinecone index '{settings.PINECONE_INDEX}' not found. "
            "Create it (dimension=768, metric=cosine) or update PINECONE_INDEX."
        )
    return _pinecone_index


_MISSING = object()


def configure_test_dependencies(
    *,
    mongo_db_override=_MISSING,
    pinecone_index=_MISSING,
    gemini_client_override=_MISSING,
):
    """
    Allow tests to inject lightweight doubles for external services without
    touching the production initialization code path.
    """

    global mongo_db, _pinecone_index, gemini_client

    if mongo_db_override is not _MISSING:
        mongo_db = mongo_db_override

    if pinecone_index is not _MISSING:
        _pinecone_index = pinecone_index

    if gemini_client_override is not _MISSING:
        gemini_client = gemini_client_override
