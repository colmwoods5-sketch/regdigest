"""Small HTTP helper: one polite session, timeouts, retries on transient errors."""
from __future__ import annotations

import time

import requests

USER_AGENT = (
    "IrishRegDigest/0.1 (regulatory monitoring bot; "
    "+https://github.com/colmwoods5-sketch)"
)

_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        _session = s
    return _session


TRANSIENT = {429, 500, 502, 503, 504}


def get(url: str, timeout: int = 30, retries: int = 2, **kwargs) -> requests.Response:
    """GET with retries for network errors and 429/5xx. Other 4xx raise at once."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = session().get(url, timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            last_exc = exc
        else:
            if resp.status_code in TRANSIENT and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            resp.raise_for_status()
            return resp
        if attempt < retries:
            time.sleep(2 * (attempt + 1))
    assert last_exc is not None
    raise last_exc
