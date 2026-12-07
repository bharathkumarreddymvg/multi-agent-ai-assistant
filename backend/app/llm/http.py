import asyncio
import random
import httpx
from app.core.errors import ProviderError, ProviderUnavailable, RateLimited

RETRY_STATUS = {429, 500, 502, 503, 504}


async def request_with_retry(client: httpx.AsyncClient, method: str, url: str, *, retries: int = 2,
                             **kwargs) -> httpx.Response:
    """Retry on transport errors and 429/5xx with exponential backoff + jitter."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = await client.request(method, url, **kwargs)
            if resp.status_code in RETRY_STATUS and attempt < retries:
                delay = _retry_after(resp) or (2 ** attempt + random.random())
                await asyncio.sleep(min(delay, 20))
                continue
            return resp
        except (httpx.TransportError, httpx.TimeoutException) as e:
            last = e
            if attempt < retries:
                await asyncio.sleep(2 ** attempt + random.random())
    raise ProviderUnavailable(f"Could not reach {url}: {type(last).__name__}: {last}")


def _retry_after(resp: httpx.Response) -> float | None:
    v = resp.headers.get("retry-after")
    try:
        return float(v) if v else None
    except ValueError:
        return None


def raise_for_provider(resp: httpx.Response, provider: str) -> None:
    if resp.status_code < 400:
        return
    body = resp.text[:500]
    if resp.status_code == 429:
        raise RateLimited(f"{provider} rate limit hit", details={"body": body})
    if resp.status_code in (401, 403):
        raise ProviderError(f"{provider} authentication/permission error ({resp.status_code})", details={"body": body})
    if resp.status_code == 404:
        raise ProviderError(f"{provider}: model or endpoint not found (404). {body}")
    raise ProviderError(f"{provider} returned HTTP {resp.status_code}", details={"body": body})
