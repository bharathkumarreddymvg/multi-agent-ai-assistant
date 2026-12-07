import asyncio
import json
import logging
import time
import uuid
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.agents.registry import get_agent_registry
from app.api.deps import limit_user
from app.api.schemas import (ChatIn, ChatOut, ConversationDetail, ConversationOut, ConversationPatch)
from app.core.errors import NotFound
from app.database.models import (AgentExecution, AgentTask, AuditLog, Conversation, Message, User, UserProfile)
from app.database.session import get_db, session_scope
from app.embeddings.spaces import get_active_space
from app.guardrails.guards import check_output
from app.llm.base import ChatMessage
from app.llm.gateway import LLMContext, get_llm_gateway
from app.logging.setup import request_id_var, trace_id_var
from app.memory.service import memory_context, recent_history
from app.orchestrator.graph import Orchestrator
from app.config import get_settings

router = APIRouter(tags=["chat"])
log = logging.getLogger("omnimind.chat")


def _owned_conversation(db: Session, user: User, cid: uuid.UUID) -> Conversation:
    c = db.get(Conversation, cid)
    if not c or c.user_id != user.id or c.tenant_id != user.tenant_id:
        raise NotFound("Conversation not found")  # same error for missing and foreign (no existence leak)
    return c


def _prepare(db: Session, user: User, body: ChatIn):
    profile = db.get(UserProfile, user.id) or UserProfile(user_id=user.id)
    if body.conversation_id:
        conv = _owned_conversation(db, user, body.conversation_id)
    else:
        conv = Conversation(tenant_id=user.tenant_id, user_id=user.id, title=body.message[:60])
        db.add(conv)
        db.flush()
    hist = [ChatMessage(role=m.role, content=m.content) for m in recent_history(db, conv.id)]
    db.add(Message(conversation_id=conv.id, role="user", content=body.message))
    ex = AgentExecution(tenant_id=user.tenant_id, user_id=user.id, conversation_id=conv.id,
                        request_id=request_id_var.get(), trace_id=trace_id_var.get())
    db.add(ex)
    db.flush()
    sp = get_active_space(db)
    state = {
        "user_id": str(user.id), "message": body.message, "history": hist, "memory_text": memory_context(db, user.id),
        "allow_cloud": bool(profile.allow_cloud_llm),
        "llm_ctx": LLMContext(provider=profile.llm_provider, model=profile.llm_model,
                              allow_cloud=bool(profile.allow_cloud_llm), user_id=str(user.id),
                              request_id=request_id_var.get()),
        "embed_provider": sp.embedding_model.provider if sp else None,
        "embed_model": sp.embedding_model.model if sp else None,
    }
    return conv.id, ex.id, state


def _finish(user_id, conv_id, ex_id, result: dict, latency_ms: int, error: str | None = None) -> dict:
    s = get_settings()
    answer = check_output(result.get("answer", ""), [s.secret_key, s.gemini_api_key or "", s.langsmith_api_key or ""])
    plan = result.get("plan")
    agents = [{"id": a, "name": get_agent_registry().specs[a].name} for a in (plan.agent_ids if plan else [])]
    with session_scope() as db:
        msg = Message(conversation_id=conv_id, role="assistant", content=answer, agents_used=agents,
                      citations=result.get("citations", []),
                      meta={"gaps": result.get("gaps", []), "mode": plan.mode if plan else None})
        db.add(msg)
        db.flush()
        ex = db.get(AgentExecution, ex_id)
        ex.status, ex.error, ex.latency_ms = ("failed" if error else "completed"), error, latency_ms
        ex.execution_mode = plan.mode if plan else None
        ex.plan = plan.model_dump() if plan else {}
        for r in result.get("responses", []):
            db.add(AgentTask(execution_id=ex_id, user_id=user_id, kind="agent_run", agent_id=r.agent_id,
                             status="failed" if r.error else "done", error=r.error, latency_ms=r.latency_ms,
                             result={"provider": r.provider, "model": r.model, "prompt_tokens": r.prompt_tokens,
                                     "completion_tokens": r.completion_tokens}))
        conv = db.get(Conversation, conv_id)
        conv.updated_at = func.now()
        db.add(AuditLog(user_id=user_id, action="chat", resource=str(conv_id),
                        detail={"agents": [a["id"] for a in agents]}))
        mid = msg.id
    return {"message_id": mid, "answer": answer, "agents": agents, "mode": plan.mode if plan else "general"}


@router.post("/chat", response_model=None)
async def chat(body: ChatIn, request: Request, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    conv_id, ex_id, state = _prepare(db, user, body)
    db.commit()  # persist the user message even if generation later fails
    orch = Orchestrator(get_agent_registry(), get_llm_gateway())
    t0 = time.perf_counter()

    if not body.stream:
        try:
            result = await orch.run(state)
            out = await asyncio.to_thread(_finish, user.id, conv_id, ex_id, result, int((time.perf_counter() - t0) * 1000))
        except Exception as e:
            log.exception("chat failed")
            await asyncio.to_thread(_finish, user.id, conv_id, ex_id, {"answer": ""}, int((time.perf_counter() - t0) * 1000),
                                    f"{type(e).__name__}: {e}")
            raise
        return ChatOut(conversation_id=conv_id, message_id=out["message_id"], answer=out["answer"], agents=out["agents"],
                       mode=out["mode"], citations=result.get("citations", []), gaps=result.get("gaps", []),
                       request_id=request_id_var.get())

    queue: asyncio.Queue = asyncio.Queue()

    async def emit(t: str, d: dict):
        await queue.put((t, d))

    async def worker():
        try:
            result = await orch.run(state, emit=emit, stream_tokens=True)
            out = await asyncio.to_thread(_finish, user.id, conv_id, ex_id, result, int((time.perf_counter() - t0) * 1000))
            await queue.put(("final", {"conversation_id": str(conv_id), "message_id": str(out["message_id"]),
                                       "answer": out["answer"], "citations": result.get("citations", []),
                                       "gaps": result.get("gaps", []), "agents": out["agents"], "mode": out["mode"],
                                       "request_id": request_id_var.get()}))
        except Exception as e:
            log.exception("stream chat failed")
            await asyncio.to_thread(_finish, user.id, conv_id, ex_id, {"answer": ""}, 0, f"{type(e).__name__}: {e}")
            await queue.put(("error", {"message": f"{type(e).__name__}: {e}"}))
        finally:
            await queue.put(("done", {}))

    task = asyncio.create_task(worker())

    async def gen():
        try:
            while True:
                if await request.is_disconnected():
                    task.cancel()  # cancellation support
                    break
                try:
                    t, d = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"event: {t}\ndata: {json.dumps(d, default=str)}\n\n"
                if t == "done":
                    break
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(q: str | None = None, limit: int = 50, offset: int = 0, user: User = Depends(limit_user),
                       db: Session = Depends(get_db)):
    stmt = select(Conversation).where(Conversation.user_id == user.id, Conversation.tenant_id == user.tenant_id)
    if q:
        stmt = stmt.where(Conversation.title.ilike(f"%{q[:100]}%"))
    return list(db.scalars(stmt.order_by(Conversation.updated_at.desc()).limit(min(limit, 100)).offset(max(offset, 0))))


@router.get("/conversations/{cid}", response_model=ConversationDetail)
def get_conversation(cid: uuid.UUID, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    return _owned_conversation(db, user, cid)


@router.patch("/conversations/{cid}", response_model=ConversationOut)
def rename_conversation(cid: uuid.UUID, body: ConversationPatch, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    c = _owned_conversation(db, user, cid)
    c.title = body.title
    return c


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: uuid.UUID, user: User = Depends(limit_user), db: Session = Depends(get_db)):
    db.delete(_owned_conversation(db, user, cid))
    db.add(AuditLog(user_id=user.id, action="conversation.delete", resource=str(cid)))
