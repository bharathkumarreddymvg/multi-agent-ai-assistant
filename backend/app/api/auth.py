import uuid
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.deps import get_current_user, limit_ip
from app.api.schemas import LoginIn, RefreshIn, RegisterIn, TokenOut
from app.config import get_settings
from app.core.errors import AuthError, ValidationFailed
from app.core.security import (create_access_token, hash_password, hash_token, new_refresh_token, verify_password)
from app.database.models import AuditLog, RefreshToken, Tenant, User, UserProfile
from app.database.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])
_DUMMY = hash_password("dummy-password-for-timing")


def _issue(db: Session, user: User) -> TokenOut:
    raw, h = new_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=h,
                        expires_at=datetime.now(timezone.utc) + timedelta(days=get_settings().refresh_token_days)))
    return TokenOut(access_token=create_access_token(str(user.id), str(user.tenant_id), user.role), refresh_token=raw)


@router.post("/register", response_model=TokenOut, status_code=201, dependencies=[Depends(limit_ip)])
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise ValidationFailed("Email already registered")
    first = (db.scalar(select(func.count()).select_from(User)) or 0) == 0
    tenant = Tenant(name=body.email)
    db.add(tenant)
    db.flush()
    user = User(tenant_id=tenant.id, email=body.email, password_hash=hash_password(body.password),
                role="admin" if first else "user")  # first account on a fresh install is the admin
    db.add(user)
    db.flush()
    db.add(UserProfile(user_id=user.id))
    db.add(AuditLog(user_id=user.id, action="auth.register"))
    return _issue(db, user)


@router.post("/login", response_model=TokenOut, dependencies=[Depends(limit_ip)])
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY)
    if not user or not ok or not user.is_active:
        db.add(AuditLog(user_id=user.id if user else None, action="auth.login_failed"))
        db.commit()
        raise AuthError("Invalid email or password")
    db.add(AuditLog(user_id=user.id, action="auth.login"))
    return _issue(db, user)


@router.post("/refresh", response_model=TokenOut, dependencies=[Depends(limit_ip)])
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(body.refresh_token)))
    if not row or row.revoked or row.expires_at < datetime.now(timezone.utc):
        raise AuthError("Invalid refresh token")
    row.revoked = True  # rotation
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise AuthError("User inactive")
    return _issue(db, user)


@router.post("/logout", status_code=204)
def logout(body: RefreshIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(body.refresh_token),
                                               RefreshToken.user_id == user.id))
    if row:
        row.revoked = True
    db.add(AuditLog(user_id=user.id, action="auth.logout"))
