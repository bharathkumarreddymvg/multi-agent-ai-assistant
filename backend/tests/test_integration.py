"""Integration tests. Need: PostgreSQL+pgvector (omnimind_test DB), Redis, Ollama with both models.
Run: pytest -m integration
They create/drop tables in the TEST database only."""
import io
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client():
    from sqlalchemy import text
    from app.database.session import Base, get_engine
    import app.database.models  # noqa
    eng = get_engine()
    with eng.begin() as c:
        c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    with eng.begin() as c:
        c.execute(text("CREATE INDEX IF NOT EXISTS ix_chunks_fts ON document_chunks USING gin (to_tsvector('english', content))"))
    from app.main import app
    with TestClient(app) as c:
        yield c


def reg(client, email):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": "a-long-password-1"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_ready_reports_dependencies(client):
    body = client.get("/api/v1/ready").json()
    assert body["checks"]["postgres"]["ok"] and body["checks"]["pgvector"]["ok"]


def test_cross_user_document_access(client):
    a, b = reg(client, "a@example.com"), reg(client, "b@example.com")
    up = client.post("/api/v1/documents/upload", headers=a,
                     files={"file": ("p.txt", io.BytesIO(b"Refund policy: 30 days."), "text/plain")})
    assert up.status_code == 202
    did = up.json()["id"]
    assert client.get(f"/api/v1/documents/{did}", headers=b).status_code == 404
    assert client.delete(f"/api/v1/documents/{did}", headers=b).status_code == 404
    assert client.get(f"/api/v1/documents/{did}", headers=a).status_code == 200


def test_cross_user_conversation_access(client):
    a, b = reg(client, "c@example.com"), reg(client, "d@example.com")
    from app.database.models import Conversation, User
    from app.database.session import session_scope
    from sqlalchemy import select
    with session_scope() as db:
        u = db.scalar(select(User).where(User.email == "c@example.com"))
        c = Conversation(tenant_id=u.tenant_id, user_id=u.id, title="private")
        db.add(c); db.flush(); cid = str(c.id)
    assert client.get(f"/api/v1/conversations/{cid}", headers=b).status_code == 404
    assert client.get(f"/api/v1/conversations/{cid}", headers=a).status_code == 200


def test_memory_requires_consent(client):
    h = reg(client, "e@example.com")
    assert client.post("/api/v1/memory", headers=h, json={"content": "likes tea"}).status_code == 403
    client.put("/api/v1/settings", headers=h, json={"allow_memory": True})
    assert client.post("/api/v1/memory", headers=h, json={"content": "likes tea"}).status_code == 201


def test_unauthenticated_rejected(client):
    assert client.get("/api/v1/conversations").status_code == 401


@pytest.mark.ollama
def test_ollama_document_roundtrip_and_insufficient_evidence(client):
    import time
    h = reg(client, "f@example.com")
    up = client.post("/api/v1/documents/upload", headers=h, files={"file": (
        "policy.txt", io.BytesIO(b"Refund policy\nCustomers may request a refund within 30 days of purchase."), "text/plain")})
    did = up.json()["id"]
    for _ in range(60):
        if client.get(f"/api/v1/documents/{did}", headers=h).json()["status"] in ("ready", "failed"):
            break
        time.sleep(2)
    assert client.get(f"/api/v1/documents/{did}", headers=h).json()["status"] == "ready"
    r = client.post("/api/v1/chat", headers=h, json={"message": "According to my uploaded document, what is the refund policy?"})
    assert r.status_code == 200 and r.json()["citations"]
    r2 = client.post("/api/v1/chat", headers=h, json={"message": "According to my uploaded document, what is the CEO's salary?"})
    assert "couldn't find" in r2.json()["answer"].lower()
