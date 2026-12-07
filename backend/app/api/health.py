import httpx
from fastapi import APIRouter, Response
from sqlalchemy import text
from app.cache.redis_client import ping
from app.config import get_settings
from app.database.session import get_engine

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/ready")
async def ready(response: Response):
    s = get_settings()
    checks: dict = {}
    try:
        with get_engine().connect() as c:
            c.execute(text("SELECT 1"))
            ext = c.execute(text("SELECT extname FROM pg_extension WHERE extname='vector'")).scalar()
        checks["postgres"] = {"ok": True}
        checks["pgvector"] = {"ok": bool(ext), "detail": None if ext else "extension 'vector' not installed"}
    except Exception as e:
        checks["postgres"] = {"ok": False, "detail": type(e).__name__}
        checks["pgvector"] = {"ok": False}
    checks["redis"] = {"ok": await ping()}
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            r = await c.get(f"{s.ollama_base_url.rstrip('/')}/api/tags")
        names = [m["name"] for m in r.json().get("models", [])]
        missing = [m for m in (s.ollama_chat_model, s.ollama_embed_model) if m not in names]
        checks["ollama"] = {"ok": not missing, "detail": f"missing models: {missing}" if missing else None}
    except Exception as e:
        checks["ollama"] = {"ok": False, "detail": type(e).__name__}
    checks["gemini"] = {"ok": bool(s.gemini_api_key), "optional": True,
                        "detail": None if s.gemini_api_key else "not configured (optional)"}
    required = ["postgres", "pgvector", "redis"]
    ok = all(checks[k]["ok"] for k in required)
    if not ok:
        response.status_code = 503
    return {"status": "ready" if ok else "not_ready", "checks": checks}
