"""Shared web research engine. Provider: DuckDuckGo (see ddg_provider.py)."""
import re
from abc import ABC, abstractmethod
from typing import Optional
from pydantic import BaseModel
from app.core.errors import NotConfiguredError

FRESH = re.compile(r"\b(latest|today|current|currently|news|recent|this (week|month|year)|right now|price of|"
                   r"2025|2026|new release)\b", re.I)


class SearchHit(BaseModel):
    title: str
    url: str
    snippet: str
    published: Optional[str] = None


class SearchProvider(ABC):
    name: str

    @abstractmethod
    async def search(self, query: str, limit: int = 5) -> list[SearchHit]: ...


def needs_web(query: str, freshness_sensitive: bool) -> bool:
    return bool(FRESH.search(query)) or (freshness_sensitive and bool(re.search(r"\b(now|today|latest|current)\b", query, re.I)))


class WebResearchEngine:
    def __init__(self, provider: SearchProvider | None = None, limit: int = 5):
        self.provider, self.limit = provider, limit

    @property
    def configured(self) -> bool:
        return self.provider is not None

    async def research(self, query: str) -> list[SearchHit]:
        if not self.provider:
            raise NotConfiguredError("No web search provider configured.")
        return await self.provider.search(query, self.limit)


_engine: Optional[WebResearchEngine] = None


def get_research_engine() -> WebResearchEngine:
    global _engine
    if _engine is None:
        from app.config import get_settings
        st = get_settings()
        provider = None
        if st.web_search_enabled:
            from app.intelligence.ddg_provider import DuckDuckGoProvider
            provider = DuckDuckGoProvider()
        _engine = WebResearchEngine(provider, st.search_max_results)
    return _engine