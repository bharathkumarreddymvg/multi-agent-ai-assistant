"""Hybrid router: rules + embedding similarity + LLM classification, with ambiguity checks."""
import logging
import math
import re
from typing import Optional
from pydantic import BaseModel, Field
from app.agents.registry import AgentRegistry
from app.cache.redis_client import cache_get, cache_set
from app.embeddings.gateway import get_embedding_gateway
from app.llm.base import ChatMessage
from app.llm.gateway import LLMContext, LLMGateway
from app.config import get_settings

log = logging.getLogger("omnimind.router")
# Untuned heuristics -- measure with scripts/eval_routing.py before trusting them.
EMBED_MIN_SIM = 0.35
SEQUENTIAL_HINTS = re.compile(r"\b(then|after that|based on (that|this)|next step|followed by)\b", re.I)


class RoutingDecision(BaseModel):
    """Structured output the LLM classifier must return."""
    is_general_knowledge: bool = Field(description="true if no specialist domain is needed")
    agent_ids: list[str] = Field(default_factory=list, description="specialist agent ids, most relevant first")
    execution_mode: str = Field(default="single", description="single | sequential | parallel_synthesis")


class RoutePlan(BaseModel):
    agent_ids: list[str]
    mode: str  # general | single | sequential | parallel_synthesis
    confidence: float
    ambiguous: bool
    methods: list[str]
    rule_scores: dict[str, int] = {}
    embed_scores: dict[str, float] = {}


def rule_scores(registry: AgentRegistry, text: str) -> dict[str, int]:
    t = text.lower()
    scores: dict[str, int] = {}
    for spec in registry.specs.values():
        hits = 0
        for kw in spec.keywords:
            if " " in kw or len(kw) > 4:
                hits += 1 if kw in t else 0
            else:
                hits += 1 if re.search(rf"\b{re.escape(kw)}\b", t) else 0
        if hits:
            scores[spec.id] = hits
    return scores


def _cos(a: list[float], b: list[float]) -> float:
    d = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return d / (na * nb) if na and nb else 0.0


async def embed_scores(registry: AgentRegistry, text: str, provider: str, model: str, allow_cloud: bool) -> dict[str, float]:
    """Cosine similarity between the message and each agent's capability description."""
    gw = get_embedding_gateway()
    key = f"agentvec:{provider}:{model}:v1"
    agent_vecs = await cache_get(key)
    if not agent_vecs:
        ids = registry.ids()
        res = await gw.embed([f"{registry.specs[i].name}. {registry.specs[i].description}" for i in ids],
                             provider=provider, model=model, task="document", allow_cloud=allow_cloud)
        agent_vecs = dict(zip(ids, res.vectors))
        await cache_set(key, agent_vecs, ttl=86400)
    q = (await gw.embed([text], provider=provider, model=model, task="query", allow_cloud=allow_cloud)).vectors[0]
    return {i: _cos(q, v) for i, v in agent_vecs.items()}


class Router:
    def __init__(self, registry: AgentRegistry, gateway: LLMGateway, max_agents: int):
        self.registry, self.gateway, self.max_agents = registry, gateway, max_agents

    async def route(self, text: str, llm_ctx: LLMContext, embed_provider: Optional[str], embed_model: Optional[str],
                    allow_cloud: bool) -> RoutePlan:
        methods = ["rules"]
        rs = rule_scores(self.registry, text)
        ranked = sorted(rs.items(), key=lambda kv: kv[1], reverse=True)
        if get_settings().general_first and (not ranked or ranked[0][1] < 2):
            return RoutePlan(agent_ids=[], mode="general", confidence=0.5, ambiguous=True,methods=methods, rule_scores=rs)
        confident = bool(ranked) and (len(ranked) == 1 or ranked[0][1] > ranked[1][1] or ranked[0][1] >= 2)

        if confident:
            top = ranked[0][1]
            picked = [a for a, h in ranked if h >= max(1, top - 1)][: self.max_agents]
            mode = self._mode(picked, text)
            return RoutePlan(agent_ids=picked, mode=mode, confidence=0.85 if top >= 2 else 0.7, ambiguous=False,
                             methods=methods, rule_scores=rs)

        es: dict[str, float] = {}
        if embed_provider and embed_model:
            try:
                es = await embed_scores(self.registry, text, embed_provider, embed_model, allow_cloud)
                methods.append("embedding")
            except Exception as e:
                log.warning("embedding routing unavailable: %s", type(e).__name__)
        top_emb = [a for a, s in sorted(es.items(), key=lambda kv: kv[1], reverse=True)[:3] if s >= EMBED_MIN_SIM]
        shortlist = list(dict.fromkeys([a for a, _ in ranked] + top_emb))[:6]

        try:
            decision = await self._llm_classify(text, shortlist, llm_ctx)
            methods.append("llm")
            ids = [a for a in decision.agent_ids if a in self.registry.specs][: self.max_agents]
            if decision.is_general_knowledge or not ids:
                return RoutePlan(agent_ids=[], mode="general", confidence=0.6, ambiguous=True, methods=methods,
                                 rule_scores=rs, embed_scores=es)
            return RoutePlan(agent_ids=ids, mode=self._mode(ids, text, decision.execution_mode), confidence=0.65,
                             ambiguous=True, methods=methods, rule_scores=rs, embed_scores=es)
        except Exception as e:
            log.warning("LLM routing failed (%s); using rule/embedding fallback", type(e).__name__)
            fallback = (shortlist[:1] if shortlist else [])
            return RoutePlan(agent_ids=fallback, mode="single" if fallback else "general", confidence=0.4,
                             ambiguous=True, methods=methods, rule_scores=rs, embed_scores=es)

    def _mode(self, ids: list[str], text: str, hint: str | None = None) -> str:
        if len(ids) <= 1:
            return "single"
        if hint == "sequential" or SEQUENTIAL_HINTS.search(text):
            return "sequential"
        return "parallel_synthesis"

    async def _llm_classify(self, text: str, shortlist: list[str], ctx: LLMContext) -> RoutingDecision:
        pool = shortlist or self.registry.ids()
        catalog = "\n".join(f"- {i}: {self.registry.specs[i].description}" for i in pool)
        msgs = [ChatMessage(role="system", content=(
            "You route a user's message to specialist agents. Choose only from the ids below. "
            "Set is_general_knowledge=true if no specialist is needed.\n" + catalog)),
            ChatMessage(role="user", content=text)]
        return await self.gateway.structured(msgs, RoutingDecision, ctx)
