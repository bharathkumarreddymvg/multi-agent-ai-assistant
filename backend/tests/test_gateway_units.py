"""LLM gateway behaviour with fake providers (no network)."""
import pytest
from app.core.errors import PrivacyViolation, ProviderError
from app.llm.base import ChatMessage, GenParams, LLMProvider, LLMResult, ProviderHealth
from app.llm.gateway import LLMContext, LLMGateway
from pydantic import BaseModel


class Fake(LLMProvider):
    def __init__(self, name, fail=False, text="ok"):
        self.name, self.fail, self.text, self.calls = name, fail, text, 0

    def is_configured(self): return True

    async def chat(self, messages, model, params):
        self.calls += 1
        if self.fail:
            raise ProviderError("boom")
        return LLMResult(text=self.text, provider=self.name, model=model)

    async def stream(self, messages, model, params):
        yield self.text

    async def health(self): return ProviderHealth(provider=self.name, configured=True, reachable=True)


def gw(monkeypatch, **kw):
    g = LLMGateway({"ollama": kw.get("o", Fake("ollama")), "gemini": kw.get("g", Fake("gemini"))})
    g.s = g.s.model_copy(update={"gemini_chat_model": "gem-x", "llm_fallback_provider": kw.get("fb", "")})
    monkeypatch.setattr(g, "_record", lambda *a, **k: None)
    return g


async def test_cloud_blocked_without_consent(monkeypatch):
    g = gw(monkeypatch)
    with pytest.raises(PrivacyViolation):
        await g.chat([ChatMessage(role="user", content="hi")], LLMContext(provider="gemini"))


async def test_no_silent_fallback(monkeypatch):
    o, gm = Fake("ollama", fail=True), Fake("gemini")
    g = gw(monkeypatch, o=o, g=gm, fb="")
    with pytest.raises(ProviderError):
        await g.chat([ChatMessage(role="user", content="hi")], LLMContext(provider="ollama"))
    assert gm.calls == 0


async def test_fallback_needs_consent(monkeypatch):
    o, gm = Fake("ollama", fail=True), Fake("gemini")
    g = gw(monkeypatch, o=o, g=gm, fb="gemini")
    with pytest.raises(ProviderError):
        await g.chat([ChatMessage(role="user", content="hi")], LLMContext(provider="ollama", allow_cloud=False))
    assert gm.calls == 0
    r = await g.chat([ChatMessage(role="user", content="hi")], LLMContext(provider="ollama", allow_cloud=True))
    assert r.provider == "gemini"


async def test_structured_output_parses_fenced_json(monkeypatch):
    class M(BaseModel):
        a: int
    g = gw(monkeypatch, o=Fake("ollama", text='```json\n{"a": 3}\n```'))
    out = await g.structured([ChatMessage(role="user", content="x")], M, LLMContext(provider="ollama"))
    assert out.a == 3
