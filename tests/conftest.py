import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

# Ensure settings pick up lightweight test credentials before the app imports them.
os.environ.setdefault("TESTING", "1")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")
os.environ.setdefault("PINECONE_API_KEY", "test-pinecone-key")
os.environ.setdefault("GOOGLE_OAUTH_CLIENT_ID", "test-google-client-id")
os.environ.setdefault("GOOGLE_OAUTH_CLIENT_SECRET", "test-google-client-secret")
os.environ.setdefault("GOOGLE_OAUTH_REDIRECT_URI", "http://localhost/test")

from app import deps
from app.main import app


class DummyInsertResult:
    def __init__(self, inserted_id: str = "dummy_id"):
        self.inserted_id = inserted_id


class DummyCollection:
    def __init__(self):
        self.records: List[Dict[str, Any]] = []

    def insert_one(self, doc: Dict[str, Any]) -> DummyInsertResult:
        self.records.append(doc)
        return DummyInsertResult(str(len(self.records)))

    def find_one(self, query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        for record in self.records:
            if all(record.get(k) == v for k, v in query.items()):
                return record
        return None

    def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False):
        doc = self.find_one(query)
        if doc:
            doc.update(update.get("$set", {}))
        elif upsert:
            new_doc = {**query, **update.get("$set", {})}
            self.records.append(new_doc)


@dataclass
class DummyMongo:
    leads: DummyCollection = field(default_factory=DummyCollection)
    calendars: DummyCollection = field(default_factory=DummyCollection)


class DummyPineconeIndex:
    def __init__(self):
        self.upserts: List[Dict[str, Any]] = []

    def upsert(self, *, vectors: List[Dict[str, Any]], namespace: str):
        self.upserts.append({"vectors": vectors, "namespace": namespace})


class DummyGeminiClient:
    def __init__(self):
        self.requests: List[Dict[str, Any]] = []

    class Models:
        def embed_content(self, *args, **kwargs):
            raise RuntimeError("Dummy client should be replaced by a stubbed EmbeddingService in tests")

        def generate_content(self, *args, **kwargs):
            raise RuntimeError("Dummy client should be replaced by a stubbed LLMService in tests")

    @property
    def models(self):
        return self.Models()


@pytest.fixture(autouse=True)
def _configure_dependencies():
    pinecone = DummyPineconeIndex()
    mongo = DummyMongo()
    gemini = DummyGeminiClient()
    deps.configure_test_dependencies(
        mongo_db_override=mongo,
        pinecone_index=pinecone,
        gemini_client_override=gemini,
    )
    yield
    deps.configure_test_dependencies(
        mongo_db_override=None,
        pinecone_index=None,
        gemini_client_override=None,
    )


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
