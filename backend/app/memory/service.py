from datetime import datetime, timezone, timedelta
from typing import Optional
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from app.core.errors import Forbidden, NotFound
from app.database.models import UserMemory, UserProfile, Message


def memory_enabled(db: Session, user_id) -> bool:
    p = db.get(UserProfile, user_id)
    return bool(p and p.allow_memory)


def list_memories(db: Session, user_id, limit: int = 50) -> list[UserMemory]:
    now = datetime.now(timezone.utc)
    return list(db.scalars(select(UserMemory).where(
        UserMemory.user_id == user_id, UserMemory.consent.is_(True),
        or_(UserMemory.expires_at.is_(None), UserMemory.expires_at > now)
    ).order_by(UserMemory.created_at.desc()).limit(limit)))


def create_memory(db: Session, user, content: str, category: Optional[str], ttl_days: Optional[int]) -> UserMemory:
    if not memory_enabled(db, user.id):
        raise Forbidden("Memory is disabled. Enable it in privacy settings first (consent required).")
    m = UserMemory(tenant_id=user.tenant_id, user_id=user.id, content=content[:2000], category=category,
                   expires_at=(datetime.now(timezone.utc) + timedelta(days=ttl_days)) if ttl_days else None)
    db.add(m)
    db.flush()
    return m


def delete_memory(db: Session, user_id, memory_id) -> None:
    m = db.get(UserMemory, memory_id)
    if not m or m.user_id != user_id:
        raise NotFound("Memory not found")
    db.delete(m)


def memory_context(db: Session, user_id) -> str:
    if not memory_enabled(db, user_id):
        return ""
    return "\n".join(f"- {m.content}" for m in list_memories(db, user_id, 15))


def recent_history(db: Session, conversation_id, limit: int = 8) -> list[Message]:
    rows = list(db.scalars(select(Message).where(Message.conversation_id == conversation_id)
                           .order_by(Message.created_at.desc()).limit(limit)))
    return list(reversed(rows))
