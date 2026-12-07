"""LIVE provider tests. Skipped automatically if the provider is not available."""
import os
import httpx
import pytest
from app.config import get_settings
from app.embeddings.gateway import get_embedding_gateway
from app.llm.base import ChatMessage, GenParams
from app.llm.gateway import LLMContext, get_llm_gateway


def ollama_up():
    try:
        s = get_settings()
        names = [m["name"] for m in httpx.get(f"{s.ollama_base_url}/api/tags", timeout=3).json()["models"]]
        return s.ollama_chat_model in names and s.ollama_embed_model in names
    except Exception:
        return False


@pytest.mark.ollama
@pytest.mark.skipif(not ollama_up(), reason="Ollama or required models not available")
async def test_ollama_generation_and_stream():
    gw = get_llm_gateway()
    msgs = [ChatMessage(role="user", content="Reply with the single word: pong")]
    ctx = LLMContext(provider="ollama")
    r = await gw.chat(msgs, ctx, GenParams(max_tokens=20))
    assert r.text.strip()
    pieces = [p async for p in gw.stream(msgs, ctx, GenParams(max_tokens=20))]
    assert pieces


@pytest.mark.ollama
@pytest.mark.skipif(not ollama_up(), reason="Ollama or required models not available")
async def test_ollama_embeddings_dim_and_batch():
    r = await get_embedding_gateway().embed(["hello", "world"], provider="ollama")
    assert len(r.vectors) == 2 and all(len(v) == get_settings().embedding_dim for v in r.vectors)


@pytest.mark.gemini
@pytest.mark.skipif(not (os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_CHAT_MODEL")), reason="Gemini not configured")
async def test_gemini_generation():
    r = await get_llm_gateway().chat([ChatMessage(role="user", content="Say pong")],
                                     LLMContext(provider="gemini", allow_cloud=True), GenParams(max_tokens=20))
    assert r.text


@pytest.mark.gemini
@pytest.mark.skipif(not (os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_EMBED_MODEL")), reason="Gemini embeddings not configured")
async def test_gemini_embeddings_dim():
    r = await get_embedding_gateway().embed(["hello"], provider="gemini", allow_cloud=True)
    assert len(r.vectors[0]) == get_settings().embedding_dim
