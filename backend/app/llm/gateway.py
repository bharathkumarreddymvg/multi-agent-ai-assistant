import json
import logging
import re
from typing import AsyncIterator, Optional, Type, TypeVar
from pydantic import BaseModel, ValidationError
from app.config import get_settings
from app.core.errors import NotConfiguredError, PrivacyViolation, ProviderError, ValidationFailed
from app.llm.base import ChatMessage, GenParams, LLMProvider, LLMResult
from app.llm.gemini import GeminiProvider
from app.llm.ollama import OllamaProvider

log = logging.getLogger("omnimind.llm")
T = TypeVar("T", bound=BaseModel)
CLOUD_PROVIDERS = {"gemini"}


class LLMContext(BaseModel):
    """Per-call routing info. `allow_cloud` comes from the USER's privacy setting."""
    provider: Optional[str] = None
    model: Optional[str] = None
    allow_cloud: bool = False
    user_id: Optional[str] = None
    request_id: Optional[str] = None
    agent_id: Optional[str] = None


class LLMGateway:
    def __init__(self, providers: dict[str, LLMProvider] | None = None):
        self.s = get_settings()
        self.providers = providers or {"ollama": OllamaProvider(), "gemini": GeminiProvider()}

    def default_model(self, provider: str) -> str:
        return self.s.ollama_chat_model if provider == "ollama" else self.s.gemini_chat_model

    def _resolve(self, ctx: LLMContext) -> tuple[str, str]:
        provider = ctx.provider or self.s.default_llm_provider
        if provider not in self.providers:
            raise NotConfiguredError(f"Unknown LLM provider '{provider}'")
        model = ctx.model or self.default_model(provider)
        if not model:
            raise NotConfiguredError(f"No model configured for provider '{provider}'")
        if provider in CLOUD_PROVIDERS and not ctx.allow_cloud:
            raise PrivacyViolation(
                f"Provider '{provider}' is a cloud service. Enable 'Allow cloud processing' in your privacy settings.")
        if not self.providers[provider].is_configured():
            raise NotConfiguredError(f"Provider '{provider}' is not configured")
        return provider, model

    def _fallback(self, ctx: LLMContext, failed: str) -> tuple[str, str] | None:
        fb = self.s.llm_fallback_provider
        if not fb or fb == failed or fb not in self.providers:
            return None
        if fb in CLOUD_PROVIDERS and not ctx.allow_cloud:
            log.warning("fallback to %s skipped: user has not allowed cloud processing", fb)
            return None
        if not self.providers[fb].is_configured() or not self.default_model(fb):
            return None
        return fb, self.default_model(fb)

    async def chat(self, messages: list[ChatMessage], ctx: LLMContext | None = None,
                   params: GenParams | None = None) -> LLMResult:
        ctx, params = ctx or LLMContext(), params or GenParams()
        provider, model = self._resolve(ctx)
        try:
            res = await self.providers[provider].chat(messages, model, params)
        except ProviderError as e:
            fb = self._fallback(ctx, provider)
            self._record(ctx, provider, model, None, False, str(e))
            if not fb:
                raise
            log.warning("LLM provider %s failed (%s); using configured fallback %s", provider, e.code, fb[0])
            res = await self.providers[fb[0]].chat(messages, fb[1], params)
            provider, model = fb
        self._record(ctx, provider, model, res, True, None)
        return res

    async def stream(self, messages: list[ChatMessage], ctx: LLMContext | None = None,
                     params: GenParams | None = None) -> AsyncIterator[str]:
        ctx, params = ctx or LLMContext(), params or GenParams()
        provider, model = self._resolve(ctx)
        async for piece in self.providers[provider].stream(messages, model, params):
            yield piece

    async def structured(self, messages: list[ChatMessage], schema: Type[T], ctx: LLMContext | None = None,
                         params: GenParams | None = None, attempts: int = 2) -> T:
        params = (params or GenParams()).model_copy(update={"json_mode": True, "temperature": 0.0})
        if self._resolve(ctx or LLMContext())[0] == "ollama":
            params.json_schema = schema.model_json_schema()
        hint = ChatMessage(role="system", content=(
            "Respond with ONLY a JSON object matching this JSON schema, no prose, no markdown:\n"
            + json.dumps(schema.model_json_schema())))
        msgs = [hint, *messages]
        last: Exception | None = None
        for _ in range(attempts):
            res = await self.chat(msgs, ctx, params)
            try:
                return schema.model_validate_json(_extract_json(res.text))
            except (ValidationError, ValueError) as e:
                last = e
                msgs = [*msgs, ChatMessage(role="assistant", content=res.text),
                        ChatMessage(role="user", content=f"That was invalid ({str(e)[:200]}). Return only valid JSON.")]
        raise ValidationFailed(f"Model did not return valid structured output: {last}")

    def _record(self, ctx, provider, model, res: LLMResult | None, ok: bool, err: str | None):
        try:
            from app.database.session import session_scope
            from app.database.models import ModelUsageLog
            with session_scope() as db:
                db.add(ModelUsageLog(
                    user_id=ctx.user_id, request_id=ctx.request_id, kind="llm", provider=provider, model=model,
                    agent_id=ctx.agent_id, prompt_tokens=getattr(res, "prompt_tokens", None),
                    completion_tokens=getattr(res, "completion_tokens", None),
                    latency_ms=getattr(res, "latency_ms", None), success=ok, error=(err or None)))
        except Exception:  # usage logging must never break a request
            log.exception("failed to record model usage")

    async def health(self) -> dict:
        return {n: (await p.health()).model_dump() for n, p in self.providers.items()}


def _extract_json(text: str) -> str:
    t = text.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    if t.startswith("{") or t.startswith("["):
        return t
    m = re.search(r"\{.*\}", t, re.S)
    return m.group(0) if m else t


_gateway: LLMGateway | None = None


def get_llm_gateway() -> LLMGateway:
    global _gateway
    if _gateway is None:
        _gateway = LLMGateway()
    return _gateway
