import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.agents.registry import get_agent_registry
from app.api.deps import limit_user, require_admin
from app.api.schemas import (DocumentOut, FeedbackIn, MemoryIn, MemoryOut, SettingsIO)
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.database.models import (AgentExecution, AgentTask, AuditLog, Document, EmbeddingSpace, Feedback, User, UserProfile)
from app.database.session import get_db
from app.embeddings.spaces import describe, ensure_space
from app.llm.gateway import get_llm_gateway
from app.memory import service as mem
from app.rag.ingest import create_document, run_ingestion
from app.rag.migration import run_reembed, try_activate

router = APIRouter()


# ---------- agents ----------
@router.get("/agents", tags=["agents"])
def list_agents(user: User = Depends(limit_user)):
    reg = get_agent_registry()
    return [{"id": s.id, "name": s.name, "description": s.description, "tools": s.tools} for s in reg.specs.values()]


@router.get("/agents/{agent_id}", tags=["agents"])
def get_agent(agent_id: str, user: User = Depends(limit_user)):
    reg = get_agent_registry()
    s, c = reg.get_spec(agent_id), reg.configs[agent_id]
    return {"id": s.id, "name": s.name, "description": s.description, "focus": s.focus, "tools": s.tools,
            "namespace": s.namespace, "prompt_version": c.prompt_version, "provider": c.provider, "model": c.model,
            "freshness_sensitive": s.freshness_sensitive}


@router.get("/agents/{agent_id}/status", tags=["agents"])
def agent_status(agent_id: str, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    get_agent_registry().get_spec(agent_id)
    rows = list(db.scalars(select(AgentTask).where(AgentTask.agent_id == agent_id, AgentTask.user_id == user.id)
                           .order_by(AgentTask.created_at.desc()).limit(20)))
    failed = sum(1 for r in rows if r.status == "failed")
    return {"id": agent_id, "enabled": True, "recent_runs": len(rows), "recent_failures": failed,
            "avg_latency_ms": int(sum(r.latency_ms or 0 for r in rows) / len(rows)) if rows else None}


# ---------- documents ----------
def _own_doc(db: Session, user: User, did: uuid.UUID) -> Document:
    d = db.get(Document, did)
    if not d or d.user_id != user.id or d.tenant_id != user.tenant_id:
        raise NotFound("Document not found")
    return d


@router.post("/documents/upload", response_model=DocumentOut, status_code=202, tags=["documents"])
async def upload(bg: BackgroundTasks, file: UploadFile = File(...), user: User = Depends(limit_user),
                 db: Session = Depends(get_db)):
    data = await file.read()
    doc, dup = create_document(db, user, file.filename or "upload", file.content_type or "", data)
    db.add(AuditLog(user_id=user.id, action="document.upload", resource=str(doc.id), detail={"duplicate": dup}))
    db.commit()
    if not dup:
        bg.add_task(run_ingestion, str(doc.id))
    return doc


@router.get("/documents", response_model=list[DocumentOut], tags=["documents"])
def list_documents(limit: int = 50, offset: int = 0, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(Document).where(Document.user_id == user.id, Document.tenant_id == user.tenant_id)
                           .order_by(Document.created_at.desc()).limit(min(limit, 100)).offset(max(offset, 0))))


@router.get("/documents/{did}", response_model=DocumentOut, tags=["documents"])
def get_document(did: uuid.UUID, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    return _own_doc(db, user, did)


@router.delete("/documents/{did}", status_code=204, tags=["documents"])
def delete_document(did: uuid.UUID, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    d = _own_doc(db, user, did)
    db.delete(d)  # chunks + embeddings cascade
    db.add(AuditLog(user_id=user.id, action="document.delete", resource=str(did)))


# ---------- memory ----------
@router.get("/memory", response_model=list[MemoryOut], tags=["memory"])
def get_memory(user: User = Depends(limit_user), db: Session = Depends(get_db)):
    return mem.list_memories(db, user.id)


@router.post("/memory", response_model=MemoryOut, status_code=201, tags=["memory"])
def add_memory(body: MemoryIn, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    m = mem.create_memory(db, user, body.content, body.category, body.ttl_days)
    db.add(AuditLog(user_id=user.id, action="memory.create", resource=str(m.id)))
    return m


@router.delete("/memory/{mid}", status_code=204, tags=["memory"])
def remove_memory(mid: uuid.UUID, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    mem.delete_memory(db, user.id, mid)
    db.add(AuditLog(user_id=user.id, action="memory.delete", resource=str(mid)))


# ---------- feedback ----------
@router.post("/feedback", status_code=201, tags=["feedback"])
def feedback(body: FeedbackIn, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    from app.database.models import Conversation, Message
    if body.message_id:
        m = db.get(Message, body.message_id)
        c = db.get(Conversation, m.conversation_id) if m else None
        if not m or not c or c.user_id != user.id:
            raise NotFound("Message not found")
    db.add(Feedback(user_id=user.id, message_id=body.message_id, rating=body.rating, comment=body.comment))
    return {"ok": True}


# ---------- settings / providers ----------
@router.get("/settings", response_model=SettingsIO, tags=["settings"])
def get_settings_(user: User = Depends(limit_user), db: Session = Depends(get_db)):
    p = db.get(UserProfile, user.id)
    return SettingsIO.model_validate(p, from_attributes=True) if p else SettingsIO()


@router.put("/settings", response_model=SettingsIO, tags=["settings"])
async def put_settings(body: SettingsIO, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    gw = get_llm_gateway()
    if body.llm_provider:
        if body.llm_provider not in gw.providers or not gw.providers[body.llm_provider].is_configured():
            raise ValidationFailed(f"LLM provider '{body.llm_provider}' is not configured on the server")
        if body.llm_provider == "gemini" and not body.allow_cloud_llm:
            raise ValidationFailed("Selecting Gemini requires enabling 'allow cloud processing'")
    p = db.get(UserProfile, user.id) or UserProfile(user_id=user.id)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    db.add(p)
    db.add(AuditLog(user_id=user.id, action="settings.update", detail={"allow_cloud": body.allow_cloud_llm,
                                                                       "allow_memory": body.allow_memory}))
    return body


@router.get("/settings/providers", tags=["settings"])
async def providers(user: User = Depends(limit_user), db: Session = Depends(get_db)):
    """Only providers that are configured AND reachable are marked available; models come from the provider."""
    from app.embeddings.gateway import get_embedding_gateway
    from app.embeddings.spaces import get_active_space
    llm = await get_llm_gateway().health()
    emb = await get_embedding_gateway().health()
    sp = get_active_space(db)
    return {"llm": llm, "embeddings": emb, "active_embedding_space": describe(sp) if sp else None,
            "note": "Changing the embedding provider requires an admin re-embedding migration; it never happens silently."}


@router.get("/me", tags=["settings"])
def me(user: User = Depends(limit_user)):
    return {"id": str(user.id), "email": user.email, "role": user.role}


@router.get("/me/export", tags=["settings"])
def export_me(user: User = Depends(limit_user), db: Session = Depends(get_db)):
    """Data export (privacy): conversations, memories, documents metadata."""
    from app.database.models import Conversation, UserMemory
    convs = db.scalars(select(Conversation).where(Conversation.user_id == user.id))
    return {"email": user.email,
            "conversations": [{"id": str(c.id), "title": c.title,
                               "messages": [{"role": m.role, "content": m.content, "at": m.created_at.isoformat()}
                                            for m in c.messages]} for c in convs],
            "memories": [{"content": m.content, "category": m.category}
                         for m in db.scalars(select(UserMemory).where(UserMemory.user_id == user.id))],
            "documents": [{"filename": d.filename, "version": d.version, "status": d.status}
                          for d in db.scalars(select(Document).where(Document.user_id == user.id))]}


@router.delete("/me", status_code=204, tags=["settings"])
def delete_me(user: User = Depends(limit_user), db: Session = Depends(get_db)):
    """Account deletion: cascades conversations, documents, chunks, embeddings, memories."""
    db.add(AuditLog(user_id=None, action="account.delete", resource=str(user.id)))
    db.delete(user)


# ---------- embeddings admin (controlled migration) ----------
@router.get("/embeddings/spaces", tags=["embeddings"])
def spaces(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{**describe(s), "total": s.total_chunks, "embedded": s.embedded_chunks, "failed": s.failed_chunks}
            for s in db.scalars(select(EmbeddingSpace).order_by(EmbeddingSpace.created_at.desc()))]


@router.post("/embeddings/migrate", status_code=202, tags=["embeddings"])
def start_migration(provider: str, model: str, bg: BackgroundTasks, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    sp = ensure_space(db, provider, model, activate=False)
    if sp.status == "active":
        raise ValidationFailed("That embedding space is already active")
    db.add(AgentTask(user_id=admin.id, kind="reembed", status="pending", idempotency_key=f"reembed:{sp.id}",
                     payload={"space_id": str(sp.id)}))
    db.add(AuditLog(user_id=admin.id, action="embeddings.migrate", detail={"provider": provider, "model": model}))
    db.commit()
    bg.add_task(run_reembed, str(sp.id))
    return {"space_id": str(sp.id), "status": "building"}


@router.post("/embeddings/spaces/{sid}/activate", tags=["embeddings"])
def activate(sid: uuid.UUID, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    out = try_activate(db, sid)
    if not out["activated"]:
        raise ValidationFailed(out["reason"])
    db.add(AuditLog(user_id=admin.id, action="embeddings.activate", resource=str(sid)))
    return out
