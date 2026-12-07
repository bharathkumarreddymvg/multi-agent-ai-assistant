import json
import time
from typing import AsyncIterator
import httpx
from app.config import get_settings
from app.core.errors import NotConfiguredError, ProviderError, ProviderUnavailable
from app.llm.base import LLMProvider, ChatMessage, GenParams, LLMResult, ProviderHealth
from app.llm.http import request_with_retry, raise_for_provider

BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(LLMProvider):
    """Gemini via the public REST API (generateContent / streamGenerateContent).
    The API key is sent in the x-goog-api-key header (never in URLs/logs)."""
    name = "gemini"

    def __init__(self):
        s = get_settings()
        self.key = s.gemini_api_key
        self.timeout = s.gemini_timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.key)

    def _headers(self):
        if not self.key:
            raise NotConfiguredError("GEMINI_API_KEY is not set")
        return {"x-goog-api-key": self.key, "Content-Type": "application/json"}

    @staticmethod
    def _model_path(model: str) -> str:
        if not model:
            raise NotConfiguredError("No Gemini chat model configured (set GEMINI_CHAT_MODEL)")
        return model if model.startswith("models/") else f"models/{model}"

    def _payload(self, messages: list[ChatMessage], params: GenParams) -> dict:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in messages if m.role != "system"
        ]
        gc: dict = {"temperature": params.temperature}
        if params.max_tokens:
            gc["maxOutputTokens"] = params.max_tokens
        if params.top_p is not None:
            gc["topP"] = params.top_p
        if params.json_mode or params.json_schema:
            gc["responseMimeType"] = "application/json"
        p: dict = {"contents": contents, "generationConfig": gc}
        if system:
            p["systemInstruction"] = {"parts": [{"text": system}]}
        return p

    @staticmethod
    def _text(d: dict) -> str:
        out = []
        for cand in d.get("candidates", [])[:1]:
            for part in cand.get("content", {}).get("parts", []):
                if "text" in part:
                    out.append(part["text"])
        return "".join(out)

    async def chat(self, messages, model, params) -> LLMResult:
        t0 = time.perf_counter()
        url = f"{BASE}/{self._model_path(model)}:generateContent"
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await request_with_retry(c, "POST", url, headers=self._headers(),
                                         json=self._payload(messages, params))
            raise_for_provider(r, "gemini")
            d = r.json()
        u = d.get("usageMetadata", {})
        cands = d.get("candidates") or [{}]
        return LLMResult(
            text=self._text(d), provider=self.name, model=model,
            prompt_tokens=u.get("promptTokenCount"), completion_tokens=u.get("candidatesTokenCount"),
            latency_ms=int((time.perf_counter() - t0) * 1000), raw_finish_reason=cands[0].get("finishReason"),
        )

    async def stream(self, messages, model, params) -> AsyncIterator[str]:
        url = f"{BASE}/{self._model_path(model)}:streamGenerateContent?alt=sse"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                async with c.stream("POST", url, headers=self._headers(),
                                    json=self._payload(messages, params)) as r:
                    if r.status_code >= 400:
                        await r.aread()
                        raise_for_provider(r, "gemini")
                    async for line in r.aiter_lines():
                        if line.startswith("data:"):
                            body = line[5:].strip()
                            if not body:
                                continue
                            piece = self._text(json.loads(body))
                            if piece:
                                yield piece
        except (httpx.TransportError, httpx.TimeoutException) as e:
            raise ProviderUnavailable(f"Gemini stream failed: {type(e).__name__}: {e}")

    async def health(self) -> ProviderHealth:
        if not self.is_configured():
            return ProviderHealth(provider=self.name, configured=False, reachable=False,
                                  detail="GEMINI_API_KEY not set")
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(f"{BASE}/models?pageSize=50", headers=self._headers())
            if r.status_code >= 400:
                return ProviderHealth(provider=self.name, configured=True, reachable=False,
                                      detail=f"HTTP {r.status_code} (check API key)")
            names = [m["name"].removeprefix("models/") for m in r.json().get("models", [])
                     if "generateContent" in m.get("supportedGenerationMethods", [])]
            return ProviderHealth(provider=self.name, configured=True, reachable=True, models=names)
        except Exception as e:
            return ProviderHealth(provider=self.name, configured=True, reachable=False,
                                  detail=f"{type(e).__name__}")
