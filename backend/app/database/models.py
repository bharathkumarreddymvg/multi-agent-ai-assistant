import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import (
    String, Text, Integer, Float, Boolean, DateTime, ForeignKey, LargeBinary, UniqueConstraint,
    Index, func, text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector
from app.config import get_settings
from app.database.session import Base

DIM = get_settings().embedding_dim


def _uuid():
    return uuid.uuid4()


def _now():
    return datetime.now(timezone.utc)


class TS:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def pk():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)


class Tenant(Base, TS):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200))


class User(Base, TS):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="user")  # user | admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RefreshToken(Base, TS):
    __tablename__ = "refresh_tokens"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class UserProfile(Base, TS):
    __tablename__ = "user_profiles"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(200))
    country: Mapped[Optional[str]] = mapped_column(String(100))
    # privacy / provider settings
    allow_cloud_llm: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_memory: Mapped[bool] = mapped_column(Boolean, default=False)
    llm_provider: Mapped[Optional[str]] = mapped_column(String(30))
    llm_model: Mapped[Optional[str]] = mapped_column(String(100))
    embed_provider: Mapped[Optional[str]] = mapped_column(String(30))
    embed_model: Mapped[Optional[str]] = mapped_column(String(100))
    preferences: Mapped[dict] = mapped_column(JSONB, default=dict)


class Conversation(Base, TS):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300), default="New conversation")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    messages = relationship("Message", cascade="all, delete-orphan", order_by="Message.created_at")


class Message(Base, TS):
    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = pk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    agents_used: Mapped[list] = mapped_column(JSONB, default=list)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)


class Agent(Base, TS):
    __tablename__ = "agents"
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    system_prompt: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[int] = mapped_column(Integer, default=1)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)  # provider, model, namespace, tools...
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class AgentExecution(Base, TS):
    __tablename__ = "agent_executions"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    trace_id: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="running")
    execution_mode: Mapped[Optional[str]] = mapped_column(String(30))
    plan: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[Optional[str]] = mapped_column(Text)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer)


class AgentTask(Base, TS):
    """Per-agent task within an execution AND background jobs (ingestion, re-embedding)."""
    __tablename__ = "agent_tasks"
    id: Mapped[uuid.UUID] = pk()
    execution_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("agent_executions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # agent_run | ingest_document | reembed
    agent_id: Mapped[Optional[str]] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), unique=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[Optional[str]] = mapped_column(Text)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Document(Base, TS):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(400))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|processing|ready|failed
    error: Mapped[Optional[str]] = mapped_column(Text)
    namespace: Mapped[str] = mapped_column(String(60), default="user_documents")
    content: Mapped[bytes] = mapped_column(LargeBinary)
    __table_args__ = (UniqueConstraint("user_id", "sha256", name="uq_doc_user_hash"),)


class DocumentChunk(Base, TS):
    __tablename__ = "document_chunks"
    id: Mapped[uuid.UUID] = pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    namespace: Mapped[str] = mapped_column(String(60), default="user_documents")
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    page: Mapped[Optional[int]] = mapped_column(Integer)
    heading: Mapped[Optional[str]] = mapped_column(String(400))
    # GIN full-text index ix_chunks_fts is created in the Alembic migration (expression index).


class EmbeddingModel(Base, TS):
    __tablename__ = "embedding_models"
    id: Mapped[uuid.UUID] = pk()
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    dimensions: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("provider", "model", "dimensions"),)


class EmbeddingSpace(Base, TS):
    """One consistent embedding space. Vectors from different spaces are never compared."""
    __tablename__ = "embedding_spaces"
    id: Mapped[uuid.UUID] = pk()
    embedding_model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("embedding_models.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="building")  # building|active|retired|failed
    total_chunks: Mapped[int] = mapped_column(Integer, default=0)
    embedded_chunks: Mapped[int] = mapped_column(Integer, default=0)
    failed_chunks: Mapped[int] = mapped_column(Integer, default=0)
    embedding_model = relationship("EmbeddingModel")


class ChunkEmbedding(Base, TS):
    __tablename__ = "chunk_embeddings"
    id: Mapped[uuid.UUID] = pk()
    chunk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_chunks.id", ondelete="CASCADE"), index=True)
    space_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("embedding_spaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    embedding = mapped_column(Vector(DIM))
    __table_args__ = (
        UniqueConstraint("chunk_id", "space_id", name="uq_chunk_space"),
        Index(
            "ix_chunk_emb_hnsw", "embedding", postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class EvidenceRecord(Base, TS):
    __tablename__ = "evidence_records"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    execution_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("agent_executions.id", ondelete="CASCADE"))
    claim: Mapped[str] = mapped_column(Text)
    chunk_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("document_chunks.id", ondelete="SET NULL"))
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("source_registry.id", ondelete="SET NULL"))
    supported: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[Optional[float]] = mapped_column(Float)


class SourceRegistry(Base, TS):
    __tablename__ = "source_registry"
    id: Mapped[uuid.UUID] = pk()
    url: Mapped[str] = mapped_column(String(2000))
    title: Mapped[Optional[str]] = mapped_column(String(500))
    source_type: Mapped[str] = mapped_column(String(30), default="web")
    reliability: Mapped[Optional[float]] = mapped_column(Float)
    retrieved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ToolRegistryRow(Base, TS):
    __tablename__ = "tool_registry"
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    spec: Mapped[dict] = mapped_column(JSONB)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class UserMemory(Base, TS):
    __tablename__ = "user_memories"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    content: Mapped[str] = mapped_column(Text)
    category: Mapped[Optional[str]] = mapped_column(String(60))
    consent: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class AgentMemory(Base, TS):
    __tablename__ = "agent_memories"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[str] = mapped_column(String(50), index=True)
    content: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class RetrievalLog(Base, TS):
    __tablename__ = "retrieval_logs"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(64))
    query: Mapped[str] = mapped_column(Text)
    space_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("embedding_spaces.id", ondelete="SET NULL"))
    results: Mapped[list] = mapped_column(JSONB, default=list)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer)


class EvaluationResult(Base, TS):
    __tablename__ = "evaluation_results"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(100))
    metrics: Mapped[dict] = mapped_column(JSONB, default=dict)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)


class Feedback(Base, TS):
    __tablename__ = "feedback"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[Optional[str]] = mapped_column(Text)


class AuditLog(Base, TS):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    resource: Mapped[Optional[str]] = mapped_column(String(120))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)


class ModelUsageLog(Base, TS):
    __tablename__ = "model_usage_logs"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), index=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(20))  # llm | embedding
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    agent_id: Mapped[Optional[str]] = mapped_column(String(50))
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    completion_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer)
    cost_usd: Mapped[Optional[float]] = mapped_column(Float)  # NULL: providers here do not report cost
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[Optional[str]] = mapped_column(Text)


class ApplicationEvent(Base, TS):
    __tablename__ = "application_events"
    id: Mapped[uuid.UUID] = pk()
    level: Mapped[str] = mapped_column(String(10))
    component: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    request_id: Mapped[Optional[str]] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
