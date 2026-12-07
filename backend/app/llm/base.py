from abc import ABC, abstractmethod
from typing import AsyncIterator, Optional
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str  # system | user | assistant
    content: str


class GenParams(BaseModel):
    temperature: float = 0.4
    max_tokens: Optional[int] = 1024
    top_p: Optional[float] = None
    json_mode: bool = False
    json_schema: Optional[dict] = None


class LLMResult(BaseModel):
    text: str
    provider: str
    model: str
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    latency_ms: int = 0
    raw_finish_reason: Optional[str] = None


class ProviderHealth(BaseModel):
    provider: str
    configured: bool
    reachable: bool
    detail: str = ""
    models: list[str] = Field(default_factory=list)


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    async def chat(self, messages: list[ChatMessage], model: str, params: GenParams) -> LLMResult: ...

    @abstractmethod
    def stream(self, messages: list[ChatMessage], model: str, params: GenParams) -> AsyncIterator[str]: ...

    @abstractmethod
    async def health(self) -> ProviderHealth: ...
