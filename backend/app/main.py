import logging
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.config import get_settings
from app.core.errors import OmniMindError
from app.logging.setup import request_id_var, setup_logging, trace_id_var

log = logging.getLogger("omnimind")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.agents.registry import get_agent_registry
    from app.database.session import get_engine, session_scope
    from app.logging.observability import configure_langsmith, configure_otel
    s = get_settings()
    s.validate_required()
    setup_logging()
    engine = get_engine()
    log.info("langsmith: %s", configure_langsmith())
    log.info("otel: %s", configure_otel(app, engine))
    try:
        with session_scope() as db:
            get_agent_registry().sync_to_db(db)
    except Exception as e:
        log.error("Could not sync agents to the database (did you run `alembic upgrade head`?): %s", e)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="OmniMind AI", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_list, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def ids(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        request_id_var.set(rid)
        trace_id_var.set(uuid.uuid4().hex)
        resp = await call_next(request)
        resp.headers["x-request-id"] = rid
        resp.headers["x-content-type-options"] = "nosniff"
        return resp

    @app.exception_handler(OmniMindError)
    async def omni_handler(request: Request, exc: OmniMindError):
        if exc.status_code >= 500:
            log.error("%s: %s", exc.code, exc.message)
        return JSONResponse(status_code=exc.status_code, content={
            "error": {"code": exc.code, "message": exc.message, "request_id": request_id_var.get()}})

    @app.exception_handler(RequestValidationError)
    async def val_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": {"code": "validation_error",
                            "message": "Invalid request", "details": exc.errors()[:5] and
                            [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()[:5]],
                            "request_id": request_id_var.get()}})

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(status_code=500, content={"error": {"code": "internal_error",
                            "message": "Internal server error", "request_id": request_id_var.get()}})

    from app.api import auth, chat, health, resources
    prefix = "/api/v1"
    for r in (auth.router, chat.router, resources.router, health.router):
        app.include_router(r, prefix=prefix)
    return app


app = create_app()
