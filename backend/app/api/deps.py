import uuid
from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session
from app.cache.redis_client import rate_limit
from app.config import get_settings
from app.core.errors import AuthError, Forbidden, OmniMindError
from app.core.security import decode_access_token
from app.database.models import User
from app.database.session import get_db


class RateLimited429(OmniMindError):
    status_code = 429
    code = "rate_limited"


def get_current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    if not authorization.lower().startswith("bearer "):
        raise AuthError("Missing bearer token")
    data = decode_access_token(authorization[7:])
    user = db.get(User, uuid.UUID(data["sub"]))
    if not user or not user.is_active:
        raise AuthError("User not found or inactive")
    return user


async def limit_user(user: User = Depends(get_current_user)) -> User:
    ok, _ = await rate_limit(f"user:{user.id}", get_settings().rate_limit_per_minute)
    if not ok:
        raise RateLimited429("Too many requests, slow down")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise Forbidden("Admin only")
    return user


async def limit_ip(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    ok, _ = await rate_limit(f"ip:{ip}:{request.url.path}", 20)
    if not ok:
        raise RateLimited429("Too many requests")
