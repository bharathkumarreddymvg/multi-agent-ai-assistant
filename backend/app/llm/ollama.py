import json
import time
from typing import AsyncIterator
import httpx
from app.config import get_settings
from app.core.errors import ProviderError, ProviderUnavailable
from app.llm.base import LLMProvider, ChatMessage, GenParams, LLMResult, ProviderHealth
from app.llm.http import request_with_retry, raise_for_provider


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self):
        s = get_settings()
        self.base = s.ollama_base_url.rstrip("/")
        self.timeout = s.ollama_timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.base)

    def _payload(self, messages, model, params: GenParams, stream: bool) -> dict:
        opts = {"temperature": params.temperature}
        if params.max_tokens:
            opts["num_predict"] = params.max_tokens
        if params.top_p is not None:
            opts["top_p"] = params.top_p
        p = {"model": model, "messages": [m.model_dump() for m in messages], "stream": stream, "options": opts}
        if params.json_schema:
            p["format"] = params.json_schema
        elif params.json_mode:
            p["format"] = "json"
        return p

    async def chat(self, messages, model, params) -> LLMResult:
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=5)) as c:
            r = await request_with_retry(c, "POST", f"{self.base}/api/chat",
                                         json=self._payload(messages, model, params, False))
            self._check(r, model)
            d = r.json()
        return LLMResult(
            text=d.get("message", {}).get("content", ""), provider=self.name, model=model,
            prompt_tokens=d.get("prompt_eval_count"), completion_tokens=d.get("eval_count"),
            latency_ms=int((time.perf_counter() - t0) * 1000), raw_finish_reason=d.get("done_reason"),
        )

    async def stream(self, messages, model, params) -> AsyncIterator[str]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=5)) as c:
                async with c.stream("POST", f"{self.base}/api/chat",
                                    json=self._payload(messages, model, params, True)) as r:
                    if r.status_code >= 400:
                        await r.aread()
                        self._check(r, model)
                    async for line in r.aiter_lines():
                        if not line:
                            continue
                        d = json.loads(line)
                        if d.get("error"):
                            raise ProviderError(f"ollama: {d['error']}")
                        piece = d.get("message", {}).get("content", "")
                        if piece:
                            yield piece
                        if d.get("done"):
                            break
        except (httpx.TransportError, httpx.TimeoutException) as e:
            raise ProviderUnavailable(f"Ollama stream failed: {type(e).__name__}: {e}")

    def _check(self, r: httpx.Response, model: str):
        if r.status_code == 404:
            raise ProviderError(
                f"Ollama model '{model}' not found. Run: ollama pull {model}", details={"model": model})
        raise_for_provider(r, "ollama")

    async def list_models(self) -> list[str]:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{self.base}/api/tags")
            r.raise_for_status()
            return [m["name"] for m in r.json().get("models", [])]

    async def health(self) -> ProviderHealth:
        try:
            models = await self.list_models()
            return ProviderHealth(provider=self.name, configured=True, reachable=True, models=models)
        except Exception as e:
            return ProviderHealth(provider=self.name, configured=True, reachable=False,
                                  detail=f"{type(e).__name__}: {e}")
