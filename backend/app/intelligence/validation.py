"""Evidence validation, citation validation and knowledge-gap detection."""
import re
from typing import Optional
from pydantic import BaseModel, Field
from app.llm.base import ChatMessage
from app.llm.gateway import LLMContext, LLMGateway


class ValidationReport(BaseModel):
    answer: str
    cited_indices: list[int] = Field(default_factory=list)
    invalid_citations: list[int] = Field(default_factory=list)
    uncited_with_evidence: bool = False
    gaps: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)


_CITE = re.compile(r"\[(\d+)\]")


def validate_citations(answer: str, n_sources: int) -> ValidationReport:
    cited, invalid = [], []
    for m in _CITE.finditer(answer):
        i = int(m.group(1))
        (cited if 1 <= i <= n_sources else invalid).append(i)
    clean = answer
    for i in set(invalid):  # remove citations that point to non-existent sources
        clean = clean.replace(f"[{i}]", "")
    return ValidationReport(answer=clean, cited_indices=sorted(set(cited)), invalid_citations=sorted(set(invalid)),
                            uncited_with_evidence=bool(n_sources) and not cited)


def detect_gaps(*, retrieval: Optional[dict], asked_docs: bool, freshness_sensitive: bool, web_configured: bool,
                needs_web: bool, injection_flagged: bool) -> list[str]:
    gaps = []
    if asked_docs and (not retrieval or not retrieval.get("evidence")):
        gaps.append("retrieval_failure: no relevant passage found in the user's documents")
    elif retrieval and retrieval.get("evidence") and not retrieval.get("sufficient"):
        gaps.append("weak_evidence: retrieved passages have low similarity to the question")
    if needs_web and not web_configured:
        gaps.append("stale_information_risk: the question needs current data but no web search provider is configured")
    if injection_flagged:
        gaps.append("untrusted_content: instruction-like text was found in retrieved material and ignored")
    return gaps


class ClaimCheck(BaseModel):
    claim: str
    supported: bool


class ClaimReport(BaseModel):
    checks: list[ClaimCheck] = Field(default_factory=list)


async def verify_claims(gateway: LLMGateway, ctx: LLMContext, answer: str, sources: list[str]) -> list[str]:
    """OPTIONAL (costly on CPU): ask the LLM to list answer claims NOT supported by the sources.
    LLM judgement is itself fallible and is not proof."""
    msgs = [ChatMessage(role="system", content=(
        "List the factual claims in the ANSWER and mark each supported=true only if the SOURCES directly support it.")),
        ChatMessage(role="user", content="SOURCES:\n" + "\n---\n".join(sources) + "\n\nANSWER:\n" + answer)]
    rep = await gateway.structured(msgs, ClaimReport, ctx)
    return [c.claim for c in rep.checks if not c.supported]
