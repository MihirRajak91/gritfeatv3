import base64
import json
from urllib.parse import parse_qs, urlparse

from fastapi import status

from app.services.auth_services import AuthServices
from app.routers import chat as chat_router
from app.services import ingestion as ingestion_service
from app.routers import oauth_google


def issue_test_token() -> str:
    return AuthServices.issue_token(
        email="tester@example.com",
        user_id="user-001",
        org_id="org-xyz",
        branch_id="branch-123",
    )


def auth_header() -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_test_token()}"}


def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    assert payload["status"] == "ok"
    assert "env" in payload


def test_auth_token_endpoint(client):
    response = client.post(
        "/auth/token",
        json={
            "email": "tester@example.com",
            "user_id": "user-001",
            "org_id": "org-xyz",
            "branch_id": "branch-123",
        },
    )
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["token_type"] == "bearer"
    assert isinstance(data["access_token"], str) and data["access_token"]


def test_ingest_requires_authentication(client):
    response = client.post("/api/ingest", json={"path": "/tmp/doc.txt"})
    # Missing Authorization header triggers dependency validation error (422)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_ingest_happy_path(client, monkeypatch):
    captured = {}

    class FakeDocumentService:
        def read_and_chunk(self, path: str, size: int = 4000):
            captured["path"] = path
            captured["size"] = size
            return ["chunk-a", "chunk-b"]

    class FakeEmbeddingService:
        def embed(self, texts):
            captured["embedded_texts"] = list(texts)
            return [[0.1, 0.2], [0.3, 0.4]]

    class FakeStorageService:
        def __init__(self, ctx):
            captured["ctx"] = ctx

        def upsert(self, chunks, vecs, doc_meta):
            captured["chunks"] = list(chunks)
            captured["vectors"] = list(vecs)
            captured["doc_meta"] = dict(doc_meta)
            return {"doc_id": "doc_123"}

    monkeypatch.setattr(ingestion_service, "DocumentService", FakeDocumentService)
    monkeypatch.setattr(ingestion_service, "EmbeddingService", FakeEmbeddingService)
    monkeypatch.setattr(ingestion_service, "StorageService", FakeStorageService)

    response = client.post(
        "/api/ingest",
        headers=auth_header(),
        json={"path": "/tmp/doc.txt"},
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"doc_id": "doc_123", "ingested_chunks": 2}
    assert captured["path"] == "/tmp/doc.txt"
    assert captured["chunks"] == ["chunk-a", "chunk-b"]
    assert captured["ctx"]["org_id"] == "org-xyz"
    assert captured["doc_meta"]["path"] == "/tmp/doc.txt"


def test_chat_endpoint_delegates_to_service(client, monkeypatch):
    class FakeChatService:
        def __init__(self, ctx):
            self.ctx = ctx

        def handle_message(self, message: str, conversation_id: str | None):
            return {
                "reply": f"Echo: {message}",
                "conversation_id": conversation_id or "conv-1",
                "effects": {"handled_for": self.ctx["org_id"]},
            }

    monkeypatch.setattr(chat_router, "ChatService", FakeChatService)

    response = client.post(
        "/api/chat",
        headers=auth_header(),
        json={"message": "Hello world"},
    )

    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    assert payload["reply"] == "Echo: Hello world"
    assert payload["effects"]["handled_for"] == "org-xyz"


def _decode_state_from_auth_url(url: str) -> dict:
    encoded_state = parse_qs(urlparse(url).query)["state"][0]
    return json.loads(base64.urlsafe_b64decode(encoded_state).decode())


def test_google_oauth_init_embeds_email_in_state(client):
    response = client.get("/oauth/google/init", headers=auth_header())
    assert response.status_code == status.HTTP_200_OK
    state_payload = _decode_state_from_auth_url(response.json()["auth_url"])
    assert state_payload["email"] == "tester@example.com"


def test_google_oauth_callback_persists_credentials(client, monkeypatch):
    stored = {}

    class DummyCreds:
        token = "access-token"
        refresh_token = "refresh-token"
        token_uri = "https://oauth2.googleapis.com/token"
        client_id = "client-id"
        client_secret = "client-secret"
        scopes = ["scope-a"]
        expiry = None

    class DummyFlow:
        def fetch_token(self, code: str):
            assert code == "dummy-code"

        @property
        def credentials(self):
            return DummyCreds()

    class DummyCollection:
        def update_one(self, query, update, upsert=False):
            stored["query"] = query
            stored["doc"] = update["$set"]
            stored["upsert"] = upsert

    class DummyDB:
        calendars = DummyCollection()

    class DummyMongoClient:
        def __init__(self, uri: str):
            self.uri = uri

        def __getitem__(self, name: str):
            return DummyDB()

    monkeypatch.setattr(oauth_google, "_flow", lambda: DummyFlow())
    monkeypatch.setattr(oauth_google, "MongoClient", DummyMongoClient)

    state_payload = {
        "org_id": "org-abc",
        "branch_id": "branch-001",
        "user_id": "user-123",
        "email": "tester@example.com",
        "ts": 123456,
    }
    state = base64.urlsafe_b64encode(json.dumps(state_payload).encode()).decode()

    response = client.get(
        f"/oauth/google/callback?state={state}&code=dummy-code",
        follow_redirects=False,
    )
    assert response.status_code == status.HTTP_307_TEMPORARY_REDIRECT
    assert stored["query"]["_id"] == "cal_org-abc__branch-001"
    assert stored["doc"]["google_user_email"] == "tester@example.com"
    assert stored["upsert"] is True


def test_google_oauth_status_reflects_connection(monkeypatch, client):
    class DummyCollection:
        def __init__(self, record):
            self.record = record

        def find_one(self, query):
            return self.record

    class DummyDB:
        def __init__(self, record):
            self.calendars = DummyCollection(record)

    class DummyMongoClient:
        def __init__(self, uri: str):
            self.uri = uri

        def __getitem__(self, name: str):
            return DummyDB({"google_user_email": "tester@example.com"})

    monkeypatch.setattr(oauth_google, "MongoClient", DummyMongoClient)

    response = client.get("/oauth/google/status", headers=auth_header())
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["connected"] is True
    assert data["email"] == "tester@example.com"
