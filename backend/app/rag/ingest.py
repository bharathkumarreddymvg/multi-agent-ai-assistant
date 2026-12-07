import asyncio
import hashlib
import logging
import time
import uuid
from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from app.config import get_settings
from app.core.errors import Forbidden
from app.database.models import AgentTask, ChunkEmbedding, Document, DocumentChunk, UserProfile
from app.database.session import session_scope
from app.embeddings.gateway import get_embedding_gateway
from app.embeddings.spaces import ensure_space, get_active_space
from app.rag.extract import chunk_sections, detect_kind, extract

log = logging.getLogger("omnimind.ingest")


def create_document(db: Session, user, filename: str, content_type: str, data: bytes) -> tuple[Document, bool]:
    """Validate + store binary in PostgreSQL. Returns (document, is_duplicate)."""
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        from app.core.errors import ValidationFailed
        raise ValidationFailed(f"File larger than {s.max_upload_mb} MB")
    detect_kind(filename, content_type, data)  # raises on invalid
    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document).where(Document.user_id == user.id, Document.sha256 == digest))
    if existing:
        return existing, True
    prev = db.scalar(select(Document).where(Document.user_id == user.id, Document.filename == filename)
                     .order_by(Document.version.desc()))
    doc = Document(tenant_id=user.tenant_id, user_id=user.id, filename=filename[:400], content_type=content_type,
                   size_bytes=len(data), sha256=digest, version=(prev.version + 1) if prev else 1, content=data)
    db.add(doc)
    db.flush()
    db.add(AgentTask(user_id=user.id, kind="ingest_document", status="pending",
                     idempotency_key=f"ingest:{doc.id}", payload={"document_id": str(doc.id)}))
    return doc, False


def run_ingestion(document_id: str) -> None:
    """Runs in a worker thread (FastAPI BackgroundTasks). Status persisted in PostgreSQL."""
    t0 = time.perf_counter()
    with session_scope() as db:
        task = db.scalar(select(AgentTask).where(AgentTask.idempotency_key == f"ingest:{document_id}"))
        doc = db.get(Document, uuid.UUID(document_id))
        if not doc or (task and task.status == "done"):
            return
        if task:
            task.status, task.attempts = "running", task.attempts + 1
        doc.status = "processing"
    try:
        asyncio.run(_ingest(document_id))
        with session_scope() as db:
            doc = db.get(Document, uuid.UUID(document_id))
            doc.status, doc.error = "ready", None
            task = db.scalar(select(AgentTask).where(AgentTask.idempotency_key == f"ingest:{document_id}"))
            if task:
                task.status, task.latency_ms = "done", int((time.perf_counter() - t0) * 1000)
    except Exception as e:
        log.exception("ingestion failed for %s", document_id)
        with session_scope() as db:
            doc = db.get(Document, uuid.UUID(document_id))
            if doc:
                doc.status, doc.error = "failed", f"{type(e).__name__}: {str(e)[:500]}"
            task = db.scalar(select(AgentTask).where(AgentTask.idempotency_key == f"ingest:{document_id}"))
            if task:
                task.status, task.error = "failed", f"{type(e).__name__}: {str(e)[:500]}"


async def _ingest(document_id: str) -> None:
    gw = get_embedding_gateway()
    with session_scope() as db:
        doc = db.get(Document, uuid.UUID(document_id))
        kind = detect_kind(doc.filename, doc.content_type, doc.content)
        chunks = chunk_sections(extract(kind, doc.content))
        profile = db.get(UserProfile, doc.user_id)
        allow_cloud = bool(profile and profile.allow_cloud_llm)
        space = get_active_space(db)
        if space is None:
            s = get_settings()
            prov = (profile.embed_provider if profile and profile.embed_provider else s.default_embed_provider)
            model = (profile.embed_model if profile and profile.embed_model else gw.default_model(prov))
            space = ensure_space(db, prov, model, activate=True)
        prov, model, space_id = space.embedding_model.provider, space.embedding_model.model, space.id
        if prov == "gemini" and not allow_cloud:
            raise Forbidden("The active embedding space uses Gemini but cloud processing is disabled for this user.")
        user_id, tenant_id, ns = doc.user_id, doc.tenant_id, doc.namespace
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))  # idempotent re-run
        rows = [DocumentChunk(document_id=doc.id, tenant_id=tenant_id, user_id=user_id, namespace=ns,
                              chunk_index=i, content=c.text, page=c.page, heading=(c.heading or None))
                for i, c in enumerate(chunks)]
        db.add_all(rows)
        db.flush()
        ids = [r.id for r in rows]
        texts = [r.content for r in rows]
    res = await gw.embed(texts, provider=prov, model=model, task="document", allow_cloud=allow_cloud)
    with session_scope() as db:
        db.add_all([ChunkEmbedding(chunk_id=cid, space_id=space_id, user_id=user_id, embedding=vec)
                    for cid, vec in zip(ids, res.vectors)])
