"""Embedding Gateway: independent from the LLM Gateway."""
import math
import time
from abc import ABC, abstractmethod
from typing import Optional
import httpx
from pydantic import BaseModel
from app.config import get_settings
from app.core.errors import EmbeddingDimensionError, NotConfiguredError, ValidationFailed
from app.llm.http import request_with_retry, raise_for_provider

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
MAX_TEXT_CHARS = 8000
MAX_BATCH = 32


class EmbedResult(BaseModel):
    vectors: list[list[float]]
    provider: str
    model: str
    dimensions: int
    latency_ms: int


class EmbeddingProvider(ABC):
    name: str

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    async def embed(self, texts: list[str], model: str, dim: int, task: str) -> list[list[float]]: ...


def _normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class OllamaEmbeddings(EmbeddingProvider):
    name = "ollama"

    def __init__(self):
        s = get_settings()
        self.base, self.timeout = s.ollama_base_url.rstrip("/"), s.ollama_timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.base)

    async def embed(self, texts, model, dim, task):
        async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=5)) as c:
            r = await request_with_retry(c, "POST", f"{self.base}/api/embed", json={"model": model, "input": texts})
            if r.status_code == 404:
                raise NotConfiguredError(f"Ollama embedding model '{model}' not found. Run: ollama pull {model}")
            raise_for_provider(r, "ollama-embeddings")
            return r.json()["embeddings"]


class GeminiEmbeddings(EmbeddingProvider):
    name = "gemini"

    def __init__(self):
        s = get_settings()
        self.key, self.timeout = s.gemini_api_key, s.gemini_timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.key)

    async def embed(self, texts, model, dim, task):
        if not self.key:
            raise NotConfiguredError("GEMINI_API_KEY is not set")
        if not model:
            raise NotConfiguredError("No Gemini embedding model configured (set GEMINI_EMBED_MODEL)")
        path = model if model.startswith("models/") else f"models/{model}"
        task_type = "RETRIEVAL_QUERY" if task == "query" else "RETRIEVAL_DOCUMENT"
        body = {"requests": [{"model": path, "content": {"parts": [{"text": t}]},
                              "taskType": task_type, "outputDimensionality": dim} for t in texts]}
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await request_with_retry(c, "POST", f"{GEMINI_BASE}/{path}:batchEmbedContents",
                                         headers={"x-goog-api-key": self.key}, json=body)
            raise_for_provider(r, "gemini-embeddings")
            vecs = [e["values"] for e in r.json()["embeddings"]]
        return [_normalize(v) for v in vecs]  # truncated Matryoshka vectors must be re-normalised


class EmbeddingGateway:
    def __init__(self):
        self.s = get_settings()
        self.providers: dict[str, EmbeddingProvider] = {"ollama": OllamaEmbeddings(), "gemini": GeminiEmbeddings()}

    def default_model(self, provider: str) -> str:
        return self.s.ollama_embed_model if provider == "ollama" else self.s.gemini_embed_model

    @staticmethod
    def preprocess(texts: list[str]) -> list[str]:
        out = []
        for t in texts:
            if not isinstance(t, str):
                raise ValidationFailed("Embedding input must be text")
            t = " ".join(t.split())
            if not t:
                raise ValidationFailed("Cannot embed empty text")
            out.append(t[:MAX_TEXT_CHARS])
        return out

    async def embed(self, texts: list[str], provider: Optional[str] = None, model: Optional[str] = None,
                    task: str = "document", allow_cloud: bool = False) -> EmbedResult:
        provider = provider or self.s.default_embed_provider
        if provider not in self.providers:
            raise NotConfiguredError(f"Unknown embedding provider '{provider}'")
        if provider == "gemini" and not allow_cloud:
            from app.core.errors import PrivacyViolation
            raise PrivacyViolation("Gemini embeddings send text to Google. Enable cloud processing first.")
        p = self.providers[provider]
        if not p.is_configured():
            raise NotConfiguredError(f"Embedding provider '{provider}' is not configured")
        model = model or self.default_model(provider)
        dim = self.s.embedding_dim
        clean = self.preprocess(texts)
        t0 = time.perf_counter()
        vectors: list[list[float]] = []
        for i in range(0, len(clean), MAX_BATCH):
            vectors += await p.embed(clean[i:i + MAX_BATCH], model, dim, task)
        if len(vectors) != len(clean):
            raise EmbeddingDimensionError("Provider returned a different number of vectors than inputs")
        for v in vectors:
            if len(v) != dim:
                raise EmbeddingDimensionError(
                    f"{provider}/{model} returned {len(v)} dimensions but the pgvector space is {dim}. "
                    "Use a model with matching dimensions or create a new embedding space (scripts/reembed.py).")
        return EmbedResult(vectors=vectors, provider=provider, model=model, dimensions=dim,
                           latency_ms=int((time.perf_counter() - t0) * 1000))

    async def health(self) -> dict:
        out = {}
        for n, p in self.providers.items():
            out[n] = {"configured": p.is_configured(), "model": self.default_model(n)}
            if p.is_configured() and self.default_model(n):
                try:
                    await self.embed(["health check"], provider=n, allow_cloud=True)
                    out[n]["reachable"] = True
                except Exception as e:
                    out[n]["reachable"] = False
                    out[n]["detail"] = f"{type(e).__name__}: {str(e)[:200]}"
        return out


_gw: EmbeddingGateway | None = None


def get_embedding_gateway() -> EmbeddingGateway:
    global _gw
    if _gw is None:
        _gw = EmbeddingGateway()
    return _gw
