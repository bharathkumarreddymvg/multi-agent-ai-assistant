"""Embedding spaces: one (provider, model, dim, version) per space. Never mix spaces."""
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database.models import EmbeddingModel, EmbeddingSpace


def ensure_space(db: Session, provider: str, model: str, activate: bool = False) -> EmbeddingSpace:
    dim = get_settings().embedding_dim
    em = db.scalar(select(EmbeddingModel).where(
        EmbeddingModel.provider == provider, EmbeddingModel.model == model, EmbeddingModel.dimensions == dim))
    if not em:
        em = EmbeddingModel(provider=provider, model=model, dimensions=dim)
        db.add(em)
        db.flush()
    sp = db.scalar(select(EmbeddingSpace).where(
        EmbeddingSpace.embedding_model_id == em.id, EmbeddingSpace.status.in_(["active", "building"])
    ).order_by(EmbeddingSpace.version.desc()))
    if not sp:
        ver = (db.scalar(select(func.max(EmbeddingSpace.version)).where(
            EmbeddingSpace.embedding_model_id == em.id)) or 0) + 1
        sp = EmbeddingSpace(embedding_model_id=em.id, version=ver, status="building")
        db.add(sp)
        db.flush()
    if activate:
        activate_space(db, sp)
    return sp


def activate_space(db: Session, sp: EmbeddingSpace) -> None:
    for other in db.scalars(select(EmbeddingSpace).where(EmbeddingSpace.status == "active")):
        if other.id != sp.id:
            other.status = "retired"
    sp.status = "active"
    db.flush()


def get_active_space(db: Session) -> EmbeddingSpace | None:
    return db.scalar(select(EmbeddingSpace).where(EmbeddingSpace.status == "active"))


def describe(sp: EmbeddingSpace) -> dict:
    return {"id": str(sp.id), "provider": sp.embedding_model.provider, "model": sp.embedding_model.model,
            "dimensions": sp.embedding_model.dimensions, "version": sp.version, "status": sp.status}
