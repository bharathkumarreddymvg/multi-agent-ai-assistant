"""Master Orchestrator built with LangGraph.
Graph: guard -> route -> retrieve -> research -> execute -> validate -> END."""
import asyncio
import logging
import re
import time
from typing import Awaitable, Callable, Optional, TypedDict
from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select
from app.agents.base import AgentExecutionContext, AgentResponse, BaseAgent, AgentConfig, build_system_prompt
from app.agents.registry import AgentFactory, AgentRegistry
from app.agents.specs import AgentSpec
from app.config import get_settings
from app.database.models import Document
from app.database.session import session_scope
from app.guardrails.guards import emergency_notice, scan_for_injection, validate_user_input, wrap_untrusted
from app.intelligence.research import get_research_engine, needs_web
from app.intelligence.validation import detect_gaps, validate_citations
from app.llm.base import ChatMessage, GenParams
from app.llm.gateway import LLMContext, LLMGateway
from app.logging.observability import traceable
from app.orchestrator.router import RoutePlan, Router
from app.rag.retrieval import retrieve

log = logging.getLogger("omnimind.orchestrator")
EventCb = Callable[[str, dict], Awaitable[None]]


class OState(TypedDict, total=False):
    user_id: str
    message: str
    history: list[ChatMessage]
    memory_text: str
    llm_ctx: LLMContext
    allow_cloud: bool
    embed_provider: Optional[str]
    embed_model: Optional[str]
    plan: RoutePlan
    retrieval: Optional[dict]
    evidence_blocks: list[str]
    n_doc_sources: int
    web_hits: list[dict]
    web_failed: bool
    injection_flagged: bool
    asked_docs: bool
    responses: list[AgentResponse]
    answer: str
    citations: list[dict]
    gaps: list[str]
    notice: Optional[str]
    errors: list[str]
    timings: dict


_DOC_Q = re.compile(r"\b(my|the|this|uploaded|attached)\s+(uploaded\s+)?(document|doc|file|pdf|report|contract|policy)\b|"
                    r"\baccording to (my|the)\b", re.I)

GENERAL_SPEC = AgentSpec(id="general", name="Master Orchestrator (general knowledge)", description="General questions",
                         keywords=[], focus="general knowledge and everyday questions", tools=["calculator"])


def _count_ready_docs(user_id: str) -> int:
    with session_scope() as db:
        return db.scalar(select(func.count()).select_from(Document).where(
            Document.user_id == user_id, Document.status == "ready")) or 0


class Orchestrator:
    def __init__(self, registry: AgentRegistry, gateway: LLMGateway):
        self.registry, self.gateway = registry, gateway
        self.factory = AgentFactory(registry, gateway)
        self.s = get_settings()

    def _general_agent(self) -> BaseAgent:
        cfg = AgentConfig(id="general", name=GENERAL_SPEC.name, system_prompt=build_system_prompt(GENERAL_SPEC),
                          namespace="kb_general", allowed_tools=["calculator"], max_tokens=800)
        return BaseAgent(cfg, self.gateway)

    def build(self, emit: EventCb | None, stream_tokens: bool):
        async def ev(t: str, d: dict):
            if emit:
                await emit(t, d)

        @traceable("guard", "chain")
        async def guard(st: OState) -> OState:
            msg = validate_user_input(st["message"])
            return {"message": msg, "notice": emergency_notice(msg), "errors": [], "timings": {},
                    "asked_docs": bool(_DOC_Q.search(msg)), "injection_flagged": False}

        @traceable("route", "chain")
        async def route(st: OState) -> OState:
            t0 = time.perf_counter()
            router = Router(self.registry, self.gateway, self.s.max_agents_per_request)
            plan = await router.route(st["message"], st["llm_ctx"], st.get("embed_provider"), st.get("embed_model"),
                                      st["allow_cloud"])
            await ev("route", {"agents": [{"id": a, "name": self.registry.specs[a].name} for a in plan.agent_ids],
                               "mode": plan.mode, "confidence": plan.confidence, "methods": plan.methods})
            return {"plan": plan, "timings": {**st.get("timings", {}), "route_ms": int((time.perf_counter() - t0) * 1000)}}

        @traceable("retrieve", "retriever")
        async def retrieve_node(st: OState) -> OState:
            plan: RoutePlan = st["plan"]
            specs = [self.registry.specs[a] for a in plan.agent_ids]
            wants_docs = st["asked_docs"] or any(s.uses_documents for s in specs) or plan.mode == "general"
            blocks, retrieval, flagged = [], None, False
            if wants_docs and await asyncio.to_thread(_count_ready_docs, st["user_id"]) > 0:
                try:
                    import uuid as _u
                    retrieval = await retrieve(_u.UUID(st["user_id"]), st["message"])
                    for i, e in enumerate(retrieval["evidence"], 1):
                        if scan_for_injection(e.text).suspicious:
                            flagged = True
                        label = f"{e.filename}" + (f" p.{e.page}" if e.page else "")
                        blocks.append(wrap_untrusted("user_document", i, f"[{label}]\n{e.text}"))
                    if retrieval["evidence"] and not retrieval["sufficient"]:
                        blocks = []
                except Exception as e:
                    log.warning("retrieval failed: %s", e)
                    st.get("errors", []).append(f"retrieval: {type(e).__name__}: {e}")
            await ev("retrieval", {"used": bool(blocks), "chunks": len(blocks)})
            return {"retrieval": retrieval, "evidence_blocks": blocks, "injection_flagged": flagged,
                    "n_doc_sources": len(blocks), "web_hits": [], "web_failed": False}

        @traceable("research", "tool")
        async def research_node(st: OState) -> OState:
            plan: RoutePlan = st["plan"]
            specs = [self.registry.specs[a] for a in plan.agent_ids]
            engine = get_research_engine()
            wants = (not st["asked_docs"]) and (
                needs_web(st["message"], any(s.freshness_sensitive for s in specs)) or any(s.id == "news" for s in specs))
            if not wants or not engine.configured:
                return {}
            try:
                hits = await asyncio.wait_for(engine.research(st["message"]), timeout=30)
            except Exception as e:
                log.warning("web research failed: %s: %s", type(e).__name__, e)
                await ev("web_search", {"ok": False})
                return {"web_failed": True}
            blocks = list(st.get("evidence_blocks", []))
            base = st.get("n_doc_sources", 0)
            flagged = st.get("injection_flagged", False)
            for i, h in enumerate(hits, base + 1):
                if scan_for_injection(h.snippet).suspicious:
                    flagged = True
                blocks.append(wrap_untrusted("web", i, f"[{h.title} | {h.url} | {h.published or 'date unknown'}]\n{h.snippet}"))
            await ev("web_search", {"ok": True, "results": len(hits)})
            return {"web_hits": [h.model_dump() for h in hits], "evidence_blocks": blocks,
                    "injection_flagged": flagged, "web_failed": not hits}

        @traceable("execute", "chain")
        async def execute(st: OState) -> OState:
            plan: RoutePlan = st["plan"]
            docs_missing = st["asked_docs"] and st.get("n_doc_sources", 0) == 0
            if docs_missing:
                ans = ("I couldn't find that in your uploaded documents, so I can't answer it from them. "
                       "Try rephrasing, or check that the right document is uploaded and finished processing.")
                await ev("token", {"text": ans})
                return {"answer": ans, "responses": []}
            engine = get_research_engine()
            specs = [self.registry.specs[a] for a in plan.agent_ids]
            web_gap = any(needs_web(st["message"], s.freshness_sensitive) for s in specs) or needs_web(st["message"], False)

            def mk_ctx(prior: list[str]) -> AgentExecutionContext:
                return AgentExecutionContext(
                    user_message=st["message"], history=st.get("history", []), evidence_blocks=st.get("evidence_blocks", []),
                    memory_text=st.get("memory_text", ""), prior_agent_notes=prior, llm=st["llm_ctx"],
                    asked_about_documents=st["asked_docs"],
                    web_unavailable=bool(st.get("web_failed")) or (web_gap and not engine.configured))

            async def run_one(agent_id: str, prior: list[str], stream: bool) -> AgentResponse:
                agent = self.factory.create(agent_id) if agent_id != "general" else self._general_agent()
                await ev("agent_start", {"id": agent_id})
                cb = None
                if stream:
                    async def cb(t: str):
                        await ev("token", {"text": t})
                try:
                    r = await asyncio.wait_for(agent.run(mk_ctx(prior), cb), timeout=self.s.agent_timeout_seconds)
                except asyncio.TimeoutError:
                    r = AgentResponse(agent_id=agent_id, agent_name=agent.config.name, answer="",
                                      error="TimeoutError: agent exceeded time limit")
                await ev("agent_done", {"id": agent_id, "ok": r.error is None, "latency_ms": r.latency_ms})
                return r

            if plan.mode in ("general", "single"):
                aid = plan.agent_ids[0] if plan.agent_ids else "general"
                r = await run_one(aid, [], stream_tokens)
                return {"responses": [r], "answer": r.answer}

            if plan.mode == "sequential":
                rs, notes = [], []
                for aid in plan.agent_ids:
                    r = await run_one(aid, notes, False)
                    rs.append(r)
                    if r.answer:
                        notes.append(f"{r.agent_name}: {r.answer[:900]}")
            else:
                rs = list(await asyncio.gather(*[run_one(a, [], False) for a in plan.agent_ids]))

            ok = [r for r in rs if r.answer]
            if not ok:
                return {"responses": rs, "answer": ""}
            if len(ok) == 1:
                if stream_tokens:
                    await ev("token", {"text": ok[0].answer})
                return {"responses": rs, "answer": ok[0].answer}
            await ev("synthesis", {"status": "start"})
            ans = await self._synthesize(st, ok, emit if stream_tokens else None)
            return {"responses": rs, "answer": ans}

        @traceable("validate", "chain")
        async def validate(st: OState) -> OState:
            plan: RoutePlan = st["plan"]
            retrieval = st.get("retrieval")
            n = len(st.get("evidence_blocks", []))
            rep = validate_citations(st.get("answer", ""), n)
            ans = rep.answer
            doc_items = (retrieval or {}).get("evidence", [])[: st.get("n_doc_sources", 0)]
            all_cites = [e.citation() | {"index": i + 1, "kind": "document"} for i, e in enumerate(doc_items)]
            base = len(doc_items)
            all_cites += [{"index": base + i + 1, "kind": "web", "filename": h["title"], "url": h["url"], "page": None,
                           "heading": None, "snippet": h["snippet"][:240], "published": h.get("published")}
                          for i, h in enumerate(st.get("web_hits", []))]
            cited = [c for c in all_cites if c["index"] in rep.cited_indices]
            if not cited and all_cites:
                cited = [c | {"consulted_only": True} for c in all_cites]
            specs = [self.registry.specs[a] for a in plan.agent_ids]
            gaps = detect_gaps(
                retrieval=retrieval, asked_docs=st["asked_docs"],
                freshness_sensitive=any(s.freshness_sensitive for s in specs),
                web_configured=get_research_engine().configured,
                needs_web=needs_web(st["message"], any(s.freshness_sensitive for s in specs)),
                injection_flagged=st.get("injection_flagged", False))
            if st.get("web_failed"):
                gaps.append("web_search_failed: no usable web results were returned, so current information could not be verified")
            if st.get("injection_flagged"):
                log.warning("prompt-injection-like content in retrieved material (user=%s)", st["user_id"])
            if st.get("notice"):
                ans = f"{st['notice']}\n\n{ans}".strip()
            if not ans:
                errs = [r.error for r in st.get("responses", []) if r.error]
                ans = "I couldn't generate a response right now." + (f" ({errs[0]})" if errs else "")
            return {"answer": ans, "citations": cited, "gaps": gaps}

        g = StateGraph(OState)
        for name, fn in [("guard", guard), ("route", route), ("retrieve", retrieve_node), ("research", research_node),
                         ("execute", execute), ("validate", validate)]:
            g.add_node(name, fn)
        g.add_edge(START, "guard")
        g.add_edge("guard", "route")
        g.add_edge("route", "retrieve")
        g.add_edge("retrieve", "research")
        g.add_edge("research", "execute")
        g.add_edge("execute", "validate")
        g.add_edge("validate", END)
        return g.compile()

    async def _synthesize(self, st: OState, responses: list[AgentResponse], emit: EventCb | None) -> str:
        parts = "\n\n".join(f"### {r.agent_name}\n{r.answer}" for r in responses)
        msgs = [
            ChatMessage(role="system", content=(
                "You are the Master Orchestrator of OmniMind AI. Merge the specialist drafts into ONE coherent answer "
                "for the user. Remove duplication, resolve conflicts explicitly, keep all safety caveats, do not add "
                "new facts, and keep [n] citation markers unchanged.")),
            ChatMessage(role="user", content=f"User request:\n{st['message']}\n\nSpecialist drafts:\n{parts}")]
        params = GenParams(temperature=0.3, max_tokens=1000)
        lctx = st["llm_ctx"].model_copy(update={"agent_id": "orchestrator"})
        try:
            if emit:
                out = []
                async for piece in self.gateway.stream(msgs, lctx, params):
                    out.append(piece)
                    await emit("token", {"text": piece})
                return "".join(out).strip()
            return (await self.gateway.chat(msgs, lctx, params)).text.strip()
        except Exception as e:
            log.warning("synthesis failed (%s); returning concatenated drafts", type(e).__name__)
            text = "\n\n".join(f"**{r.agent_name}**\n{r.answer}" for r in responses)
            if emit:
                await emit("token", {"text": text})
            return text

    @traceable("omnimind_request", "chain")
    async def run(self, state: OState, emit: EventCb | None = None, stream_tokens: bool = False) -> OState:
        graph = self.build(emit, stream_tokens)
        return await graph.ainvoke(state)