import asyncio
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional
from sqlalchemy import select, func, literal_column
from app.core.errors import EmbeddingDimensionError
from app.database.models import ChunkEmbedding, Document, DocumentChunk, RetrievalLog, UserProfile
from app.database.session import session_scope
from app.embeddings.gateway import get_embedding_gateway
from app.embeddings.spaces import get_active_space

RRF_K = 60
# Untuned heuristic: minimum cosine similarity to treat vector evidence as relevant.
MIN_SIMILARITY = 0.20
STOP = set("the a an and or of to in on for with is are was were be what which who how does do did my me i your about "
           "according this that from by at as it its into than then there their they them can could should would".split())


@dataclass
class Evidence:
    chunk_id: str
    document_id: str
    filename: str
    text: str
    page: Optional[int]
    heading: Optional[str]
    score: float
    similarity: Optional[float] = None
    sources: list[str] = field(default_factory=list)

    def citation(self) -> dict:
        return {"chunk_id": self.chunk_id, "document_id": self.document_id, "filename": self.filename,
                "page": self.page, "heading": self.heading, "snippet": self.text[:240]}


def _terms(q: str) -> list[str]:
    return [w for w in dict.fromkeys(re.findall(r"[A-Za-z0-9]{3,}", q.lower())) if w not in STOP][:12]


def rewrite_query(q: str) -> str:
    """Deterministic rewrite: strip filler phrases that hurt embedding match."""
    q = re.sub(r"(?i)\b(according to|based on|in) (my|the) (uploaded )?(document|file|pdf)s?,?\s*", "", q)
    return q.strip() or q


def _rerank(query: str, items: list[Evidence]) -> list[Evidence]:
    """Lightweight lexical-coverage rerank blended with the fused score.
    NOTE: not a cross-encoder; a model reranker would need an additional model decision."""
    terms = set(_terms(query))
    if not terms:
        return items
    for e in items:
        words = set(re.findall(r"[a-z0-9]{3,}", e.text.lower()))
        cover = len(terms & words) / len(terms)
        e.score = e.score * (0.7 + 0.6 * cover)
    return sorted(items, key=lambda e: e.score, reverse=True)


def search_sync(user_id: uuid.UUID, query_vec: list[float], query: str, space_id: uuid.UUID,
                namespaces: list[str], top_k: int = 5, pool: int = 20) -> tuple[list[Evidence], float]:
    with session_scope() as db:
        dist = ChunkEmbedding.embedding.cosine_distance(query_vec).label("dist")
        vrows = db.execute(
            select(DocumentChunk, Document.filename, dist)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(ChunkEmbedding.space_id == space_id, DocumentChunk.user_id == user_id,
                   Document.user_id == user_id, Document.status == "ready",
                   DocumentChunk.namespace.in_(namespaces))
            .order_by(dist).limit(pool)).all()
        terms = _terms(query)
        frows = []
        if terms:
            tsq = func.to_tsquery(literal_column("'english'"), " | ".join(terms))
            tsv = func.to_tsvector(literal_column("'english'"), DocumentChunk.content)
            rank = func.ts_rank_cd(tsv, tsq).label("rank")
            frows = db.execute(
                select(DocumentChunk, Document.filename, rank)
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(DocumentChunk.user_id == user_id, Document.user_id == user_id, Document.status == "ready",
                       DocumentChunk.namespace.in_(namespaces), tsv.op("@@")(tsq))
                .order_by(rank.desc()).limit(pool)).all()
        fused: dict[str, Evidence] = {}
        best_sim = 0.0

        def upsert(chunk, fname, rank_pos, tag, sim=None):
            e = fused.get(str(chunk.id))
            if not e:
                e = fused[str(chunk.id)] = Evidence(
                    chunk_id=str(chunk.id), document_id=str(chunk.document_id), filename=fname, text=chunk.content,
                    page=chunk.page, heading=chunk.heading, score=0.0)
            e.score += 1.0 / (RRF_K + rank_pos)  # Reciprocal Rank Fusion
            e.sources.append(tag)
            if sim is not None:
                e.similarity = sim

        for i, (c, fn, d) in enumerate(vrows):
            sim = 1.0 - float(d)
            best_sim = max(best_sim, sim)
            upsert(c, fn, i + 1, "vector", sim)
        for i, (c, fn, _r) in enumerate(frows):
            upsert(c, fn, i + 1, "fulltext")
        ranked = _rerank(query, list(fused.values()))[:top_k]
        db.add(RetrievalLog(user_id=user_id, query=query[:1000], space_id=space_id,
                            results=[{"chunk_id": e.chunk_id, "score": round(e.score, 5), "via": e.sources} for e in ranked]))
        has_kw = bool(frows)
        return ranked, (best_sim if best_sim >= MIN_SIMILARITY or has_kw else 0.0)


async def retrieve(user_id: uuid.UUID, query: str, namespaces: Optional[list[str]] = None, top_k: int = 5) -> dict:
    """Embeds the query in the ACTIVE space only, so ingestion and retrieval share one embedding space."""
    namespaces = namespaces or ["user_documents"]
    t0 = time.perf_counter()
    with session_scope() as db:
        sp = get_active_space(db)
        if sp is None:
            return {"evidence": [], "sufficient": False, "reason": "no_documents_indexed", "latency_ms": 0}
        space_id, prov, model = sp.id, sp.embedding_model.provider, sp.embedding_model.model
        profile = db.get(UserProfile, user_id)
        allow_cloud = bool(profile and profile.allow_cloud_llm)
    q = rewrite_query(query)
    res = await get_embedding_gateway().embed([q], provider=prov, model=model, task="query", allow_cloud=allow_cloud)
    items, best = await asyncio.to_thread(search_sync, user_id, res.vectors[0], q, space_id, namespaces, top_k)
    return {"evidence": items, "sufficient": bool(items) and best > 0, "best_similarity": best,
            "space": {"provider": prov, "model": model}, "latency_ms": int((time.perf_counter() - t0) * 1000),
            "reason": None if items else "no_matching_chunks"}
