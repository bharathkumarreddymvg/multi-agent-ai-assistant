"""Controlled re-embedding into a NEW embedding space. The active space keeps serving retrieval until the
new space is fully built and explicitly activated."""
import asyncio
import logging
import uuid
from sqlalchemy import select, func
from app.database.models import (AgentTask, ChunkEmbedding, DocumentChunk, EmbeddingSpace, UserProfile)
from app.database.session import session_scope
from app.embeddings.gateway import get_embedding_gateway
from app.embeddings.spaces import activate_space

log = logging.getLogger("omnimind.reembed")
BATCH = 32


def run_reembed(space_id: str) -> None:
    asyncio.run(_reembed(uuid.UUID(space_id)))


async def _reembed(space_id: uuid.UUID) -> None:
    gw = get_embedding_gateway()
    with session_scope() as db:
        sp = db.get(EmbeddingSpace, space_id)
        prov, model = sp.embedding_model.provider, sp.embedding_model.model
        sp.total_chunks = db.scalar(select(func.count()).select_from(DocumentChunk)) or 0
        task = db.scalar(select(AgentTask).where(AgentTask.idempotency_key == f"reembed:{space_id}"))
        if task:
            task.status, task.attempts = "running", task.attempts + 1
    last_id = None
    while True:
        with session_scope() as db:
            done_ids = select(ChunkEmbedding.chunk_id).where(ChunkEmbedding.space_id == space_id)
            q = select(DocumentChunk.id, DocumentChunk.user_id, DocumentChunk.content).where(
                DocumentChunk.id.not_in(done_ids)).order_by(DocumentChunk.id).limit(BATCH)
            if last_id:
                q = q.where(DocumentChunk.id > last_id)
            rows = db.execute(q).all()
        if not rows:
            break
        last_id = rows[-1][0]
        with session_scope() as db:
            allowed = {r[1]: bool((db.get(UserProfile, r[1]) or UserProfile(user_id=r[1])).allow_cloud_llm) for r in rows}
        ok_rows = [r for r in rows if prov != "gemini" or allowed[r[1]]]
        failed = len(rows) - len(ok_rows)  # users who did not consent to cloud embeddings are never sent to Gemini
        try:
            if ok_rows:
                res = await gw.embed([r[2] for r in ok_rows], provider=prov, model=model, task="document", allow_cloud=True)
                with session_scope() as db:
                    db.add_all([ChunkEmbedding(chunk_id=r[0], space_id=space_id, user_id=r[1], embedding=v)
                                for r, v in zip(ok_rows, res.vectors)])
                    db.get(EmbeddingSpace, space_id).embedded_chunks += len(ok_rows)
        except Exception as e:
            log.error("re-embed batch failed: %s", e)
            failed += len(ok_rows)
        if failed:
            with session_scope() as db:
                db.get(EmbeddingSpace, space_id).failed_chunks += failed
    with session_scope() as db:
        sp = db.get(EmbeddingSpace, space_id)
        task = db.scalar(select(AgentTask).where(AgentTask.idempotency_key == f"reembed:{space_id}"))
        if task:
            task.status = "done" if sp.failed_chunks == 0 else "failed"
            task.result = {"embedded": sp.embedded_chunks, "failed": sp.failed_chunks, "total": sp.total_chunks}


def try_activate(db, space_id: uuid.UUID) -> dict:
    sp = db.get(EmbeddingSpace, space_id)
    if sp is None:
        return {"activated": False, "reason": "space not found"}
    actual = db.scalar(select(func.count()).select_from(ChunkEmbedding).where(ChunkEmbedding.space_id == space_id)) or 0
    total = db.scalar(select(func.count()).select_from(DocumentChunk)) or 0
    if sp.failed_chunks or actual != total:
        return {"activated": False, "reason": f"space incomplete: {actual}/{total} chunks embedded, {sp.failed_chunks} failed"}
    activate_space(db, sp)
    return {"activated": True}
