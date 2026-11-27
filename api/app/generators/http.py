"""HTTP com retry/backoff em 429/5xx (e erros de rede) para todos os provedores remotos."""

import time
from collections.abc import Callable

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("Retry-After"))
    except (TypeError, ValueError):
        return None


def request(
    method: str,
    url: str,
    *,
    retries: int = 3,
    backoff: float = 1.5,
    timeout: float = 60,
    sleep: Callable[[float], None] = time.sleep,
    client: httpx.Client | None = None,
    **kw,
) -> httpx.Response:
    """Devolve a resposta 2xx; 4xx (exceto 429) levanta direto; 429/5xx/rede tentam de novo."""
    last: Exception | None = None
    own = client or httpx.Client(follow_redirects=True)
    try:
        for attempt in range(retries + 1):
            try:
                resp = own.request(method, url, timeout=timeout, **kw)
                if resp.status_code in RETRY_STATUS and attempt < retries:
                    sleep(_retry_after(resp) or backoff * (2**attempt))
                    continue
                resp.raise_for_status()
                return resp
            except (httpx.TransportError, httpx.TimeoutException) as e:
                last = e
                if attempt >= retries:
                    raise
                sleep(backoff * (2**attempt))
        raise last or RuntimeError("retry esgotado")
    finally:
        if client is None:
            own.close()


def get(url: str, **kw) -> httpx.Response:
    return request("GET", url, **kw)


def post(url: str, **kw) -> httpx.Response:
    return request("POST", url, **kw)
