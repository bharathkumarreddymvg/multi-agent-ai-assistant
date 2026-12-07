import asyncio
import re
from app.config import get_settings
from app.core.errors import NotConfiguredError, ProviderError
from app.intelligence.research import SearchHit, SearchProvider

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_LONGNUM = re.compile(r"\b\d{6,}\b")


def redact_query(q: str) -> str:
    q = _EMAIL.sub("", q)
    q = _LONGNUM.sub("", q)
    return " ".join(q.split())[:200]


class DuckDuckGoProvider(SearchProvider):
    name = "duckduckgo"

    def _search_sync(self, query: str, limit: int) -> list[SearchHit]:
        try:
            from ddgs import DDGS
        except ImportError:
            raise NotConfiguredError("Package 'ddgs' is not installed. Run: pip install ddgs")
        s = get_settings()
        tl = s.search_timelimit or None
        hits: list[SearchHit] = []
        seen: set[str] = set()
        ddg = DDGS()
        for kind in ("news", "text"):
            try:
                rows = (ddg.news(query, region=s.search_region, timelimit=tl, max_results=limit)
                        if kind == "news" else
                        ddg.text(query, region=s.search_region, timelimit=tl, max_results=limit))
            except Exception:
                rows = []
            for r in rows or []:
                url = r.get("url") or r.get("href") or ""
                if not url or url in seen:
                    continue
                seen.add(url)
                hits.append(SearchHit(title=(r.get("title") or "")[:200], url=url,
                                      snippet=(r.get("body") or "")[:600], published=r.get("date")))
            if len(hits) >= limit:
                break
        return hits[:limit]

    async def search(self, query: str, limit: int = 5) -> list[SearchHit]:
        q = redact_query(query)
        if not q:
            return []
        try:
            return await asyncio.to_thread(self._search_sync, q, limit)
        except NotConfiguredError:
            raise
        except Exception as e:
            raise ProviderError(f"DuckDuckGo search failed: {type(e).__name__}: {e}")