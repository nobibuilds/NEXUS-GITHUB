"""core/research/providers.py — web search behind one interface.

    search(query, news=False, max_results=8, budget=None) -> list[dict]
        rows {"title", "url", "snippet", "date", "provider", "canonical"}

Providers, tried in the configured order until enough results arrive:

    ddg       DuckDuckGo through the `ddgs` package. Free, no key. Default.
    brave     Brave Search API (needs a key)
    tavily    Tavily search API (needs a key)
    searxng   a SearXNG instance the owner runs (needs its URL)

Settings live in config/api_keys.json under plugin_config["research"] and are
edited through memory/config_manager — never written directly:

    {"providers": ["ddg", "brave"], "brave_api_key": "...", "tavily_api_key": "...",
     "searxng_url": "https://search.example", "cache_minutes": 20}

RELIABILITY
    every call has a timeout; a failing provider is retried at most once and then
    parked for two minutes (circuit breaker), so a dead provider costs one
    round-trip, not one per search; identical searches within cache_minutes are
    answered from an in-memory LRU cache; results are de-duplicated by canonical
    URL; a Budget object caps the number of searches and the wall-clock time of a
    research run, and carries the cancellation flag.

Search results are untrusted: callers wrap anything shown to a model with
core.outcome.untrusted.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field

from core.research.quality import dedupe

_TIMEOUT = 12.0
_PARK_SECONDS = 120.0
_CACHE_MAX = 256


class Cancelled(RuntimeError):
    """The research run was cancelled."""


class BudgetExceeded(RuntimeError):
    """The research run has used its searches or its time."""


@dataclass
class Budget:
    max_searches: int = 12
    max_seconds: float = 90.0
    max_pages: int = 8
    searches: int = 0
    pages: int = 0
    started: float = field(default_factory=time.monotonic)
    cancel: threading.Event = field(default_factory=threading.Event)

    def left(self) -> float:
        return self.max_seconds - (time.monotonic() - self.started)

    def check(self) -> None:
        if self.cancel.is_set():
            raise Cancelled("research cancelled")
        if self.left() <= 0:
            raise BudgetExceeded("research time budget used")

    def take_search(self) -> None:
        self.check()
        if self.searches >= self.max_searches:
            raise BudgetExceeded("search budget used")
        self.searches += 1

    def take_page(self) -> bool:
        self.check()
        if self.pages >= self.max_pages:
            return False
        self.pages += 1
        return True


def _settings() -> dict:
    try:
        from memory.config_manager import get_plugin_config
        return dict(get_plugin_config("research") or {})
    except Exception:
        return {}


# ── providers ───────────────────────────────────────────────────────────────
def _ddg(query: str, news: bool, n: int, cfg: dict) -> list[dict]:
    # Through actions/web_search, which owns the ddgs package quirks.
    from actions import web_search as ws
    rows = ws._ddg_news(query, max_results=n) if news else ws._ddg_search(query, max_results=n)
    return [{"title": r.get("title", ""), "url": r.get("url") or r.get("href") or "",
             "snippet": r.get("snippet") or r.get("body") or "", "date": r.get("date", "") or ""}
            for r in rows or []]


def _brave(query: str, news: bool, n: int, cfg: dict) -> list[dict]:
    import requests
    key = str(cfg.get("brave_api_key") or "").strip()
    if not key:
        raise LookupError("no key")
    url = "https://api.search.brave.com/res/v1/" + ("news/search" if news else "web/search")
    r = requests.get(url, params={"q": query, "count": min(20, n)}, timeout=_TIMEOUT,
                     headers={"Accept": "application/json", "X-Subscription-Token": key})
    r.raise_for_status()
    data = r.json()
    items = data.get("results") if news else (data.get("web") or {}).get("results")
    return [{"title": i.get("title", ""), "url": i.get("url", ""), "snippet": i.get("description", ""),
             "date": i.get("age", "") or i.get("page_age", "")} for i in items or []]


def _tavily(query: str, news: bool, n: int, cfg: dict) -> list[dict]:
    import requests
    key = str(cfg.get("tavily_api_key") or "").strip()
    if not key:
        raise LookupError("no key")
    r = requests.post("https://api.tavily.com/search", timeout=_TIMEOUT, json={
        "api_key": key, "query": query, "max_results": min(20, n),
        "topic": "news" if news else "general", "include_answer": False})
    r.raise_for_status()
    return [{"title": i.get("title", ""), "url": i.get("url", ""), "snippet": i.get("content", ""),
             "date": i.get("published_date", "")} for i in r.json().get("results") or []]


def _searxng(query: str, news: bool, n: int, cfg: dict) -> list[dict]:
    import requests
    base = str(cfg.get("searxng_url") or "").strip().rstrip("/")
    if not base.startswith(("https://", "http://")):
        raise LookupError("no instance")
    r = requests.get(base + "/search", timeout=_TIMEOUT, params={
        "q": query, "format": "json", "categories": "news" if news else "general"})
    r.raise_for_status()
    return [{"title": i.get("title", ""), "url": i.get("url", ""), "snippet": i.get("content", ""),
             "date": i.get("publishedDate", "") or ""} for i in (r.json().get("results") or [])[:n]]


PROVIDERS = {"ddg": _ddg, "brave": _brave, "tavily": _tavily, "searxng": _searxng}

_parked: dict[str, float] = {}
_cache: "OrderedDict[tuple, tuple[float, list]]" = OrderedDict()
_lock = threading.Lock()
_stats = {"searches": 0, "cache_hits": 0, "provider_errors": 0}


def configured() -> list[str]:
    cfg = _settings()
    order = [p for p in (cfg.get("providers") or ["ddg", "brave", "tavily", "searxng"]) if p in PROVIDERS]
    usable = []
    for p in order:
        if p == "ddg" or (p == "brave" and cfg.get("brave_api_key")) or (
                p == "tavily" and cfg.get("tavily_api_key")) or (p == "searxng" and cfg.get("searxng_url")):
            usable.append(p)
    return usable or ["ddg"]


def stats() -> dict:
    with _lock:
        return dict(_stats, parked=sorted(p for p, t in _parked.items() if t > time.monotonic()),
                    cached=len(_cache))


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _call(name: str, fn, query: str, news: bool, n: int, cfg: dict) -> list[dict]:
    """One provider, one retry, a hard deadline; parks the provider when it keeps failing."""
    def run(box):
        try:
            box["rows"] = fn(query, news, n, cfg)
        except Exception as e:                       # provider code or network
            box["err"] = e

    last = None
    for attempt in range(2):
        # A late timed-out worker must never overwrite its retry's result.
        box = {}
        th = threading.Thread(target=run, args=(box,), daemon=True, name=f"search-{name}")
        th.start()
        th.join(_TIMEOUT + 2)
        if th.is_alive():
            last = TimeoutError(f"{name} timed out")
        elif "err" in box:
            last = box.pop("err")
            if isinstance(last, LookupError):        # not configured: no retry, no parking
                raise last
        else:
            return [r for r in box.get("rows") or [] if str(r.get("url") or "").startswith(("http://", "https://"))]
        if attempt == 0:
            time.sleep(0.4)
    with _lock:
        _parked[name] = time.monotonic() + _PARK_SECONDS
        _stats["provider_errors"] += 1
    raise RuntimeError(f"{name}: {type(last).__name__}: {last}")


def search(query: str, news: bool = False, max_results: int = 8, budget: Budget | None = None,
           providers: list[str] | None = None) -> list[dict]:
    """De-duplicated results from the first providers that answer. [] when none did."""
    q = " ".join(str(query or "").split())[:400]
    if not q:
        return []
    n = max(1, min(20, int(max_results or 8)))
    cfg = _settings()
    ttl = max(0.0, float(cfg.get("cache_minutes", 20) or 0)) * 60
    key = (q.lower(), bool(news), n)
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] <= ttl:
            _cache.move_to_end(key)
            _stats["cache_hits"] += 1
            return [dict(r) for r in hit[1]]
    if budget is not None:
        budget.take_search()
    with _lock:
        _stats["searches"] += 1
    rows, errors = [], []
    for name in providers or configured():
        if budget is not None:
            budget.check()
        with _lock:
            if _parked.get(name, 0) > time.monotonic():
                continue
        try:
            got = _call(name, PROVIDERS[name], q, news, n, cfg)
        except LookupError:
            continue
        except Exception as e:
            errors.append(str(e))
            continue
        for r in got:
            r["provider"] = name
        rows = dedupe(rows + got)
        if len(rows) >= n:
            break
    rows = rows[:n]
    if rows and ttl:
        with _lock:
            _cache[key] = (time.monotonic(), [dict(r) for r in rows])
            while len(_cache) > _CACHE_MAX:
                _cache.popitem(last=False)
    if not rows and errors:
        print("[Research] every search provider failed: " + " | ".join(errors)[:300])
    return rows
