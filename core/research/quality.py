"""core/research/quality.py — judging sources and evidence, in code.

    canonical_url()   one key per page: scheme, "www.", "m.", tracking
                      parameters, fragments and trailing slashes do not make a
                      second source
    credibility()     a transparent 0-100 score with the reasons that produced it
                      (official / academic / reference / established news /
                      documentation / forum / social / content farm). It is a
                      prior, not a verdict: the report shows it, it never hides
                      a source
    published_date()  the publication or update date a page states (meta tags,
                      JSON-LD, <time>, or a dated line near the top), or None
    freshness()       fresh / dated / stale / unknown for a date and a topic
    contradictions()  findings that disagree: explicit "contradicts" stances, and
                      the same quantity reported with different numbers by
                      different sources
    reformulate()     alternative queries for a question: a year for
                      time-sensitive topics, an exact-phrase variant, an
                      official-documentation variant for technical ones

Nothing here makes a network request.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_TRACKING = re.compile(r"^(?:utm_\w+|fbclid|gclid|dclid|msclkid|mc_[ce]id|igshid|ref|ref_src|"
                       r"spm|si|feature|_hs\w+|yclid|ocid|cmpid|share)$", re.I)


def canonical_url(url: str) -> str:
    try:
        p = urlparse(str(url or "").strip())
    except ValueError:
        return str(url or "").strip()
    if p.scheme not in ("http", "https") or not p.hostname:
        return str(url or "").strip()
    host = p.hostname.lower()
    for prefix in ("www.", "m.", "mobile.", "amp."):
        if host.startswith(prefix) and host.count(".") >= 2:
            host = host[len(prefix):]
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    path = re.sub(r"/{2,}", "/", p.path or "/")
    path = re.sub(r"/(?:amp|index\.html?)/?$", "/", path)
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                             if not _TRACKING.match(k)))
    return urlunparse(("https", host + port, path, "", query, ""))


def dedupe(rows: list[dict], key: str = "url") -> list[dict]:
    """Rows with a new canonical URL and a new title, in their original order."""
    seen_u, seen_t, out = set(), set(), []
    for r in rows or []:
        u = canonical_url(r.get(key, ""))
        t = re.sub(r"\W+", " ", str(r.get("title") or "").lower()).strip()
        if not u or u in seen_u or (t and len(t) > 25 and t in seen_t):
            continue
        seen_u.add(u)
        if t:
            seen_t.add(t)
        out.append(dict(r, canonical=u))
    return out


# ── credibility ─────────────────────────────────────────────────────────────
_OFFICIAL_TLD = re.compile(r"\.(?:gov|mil|gov\.\w\w|gob\.\w\w|gouv\.\w\w|govt\.\w\w|int)$")
_ACADEMIC_TLD = re.compile(r"\.(?:edu|ac\.\w\w|edu\.\w\w)$")
_REFERENCE = {"wikipedia.org": 62, "britannica.com": 75, "who.int": 90, "un.org": 85, "worldbank.org": 85,
              "imf.org": 85, "oecd.org": 85, "nature.com": 88, "science.org": 88, "sciencedirect.com": 80,
              "springer.com": 80, "arxiv.org": 70, "pubmed.ncbi.nlm.nih.gov": 88, "nih.gov": 90,
              "ieee.org": 82, "acm.org": 82, "jstor.org": 80, "scholar.google.com": 60}
_DOCS = {"docs.python.org": 92, "python.org": 88, "learn.microsoft.com": 90, "microsoft.com": 80,
         "developer.mozilla.org": 90, "docs.github.com": 88, "github.com": 68, "pypi.org": 78,
         "npmjs.com": 72, "readthedocs.io": 75, "readthedocs.org": 75, "developer.apple.com": 88,
         "developer.android.com": 88, "cloud.google.com": 85, "ai.google.dev": 85,
         "docs.anthropic.com": 88, "platform.openai.com": 85, "openai.com": 78, "anthropic.com": 78,
         "kernel.org": 85, "rust-lang.org": 88, "nodejs.org": 88, "qt.io": 85, "doc.qt.io": 88}
_NEWS = {"reuters.com": 85, "apnews.com": 85, "bbc.com": 80, "bbc.co.uk": 80, "nytimes.com": 78,
         "theguardian.com": 76, "washingtonpost.com": 76, "ft.com": 80, "economist.com": 80,
         "bloomberg.com": 80, "wsj.com": 78, "aljazeera.com": 72, "dawn.com": 74, "thenews.com.pk": 66,
         "tribune.com.pk": 66, "geo.tv": 62, "arstechnica.com": 74, "theverge.com": 68,
         "techcrunch.com": 66, "wired.com": 70, "cnbc.com": 72, "npr.org": 78, "nature.com/news": 85}
_FORUM = {"stackoverflow.com": 64, "stackexchange.com": 62, "superuser.com": 60, "reddit.com": 42,
          "quora.com": 32, "medium.com": 45, "dev.to": 48, "news.ycombinator.com": 45,
          "answers.microsoft.com": 52, "discuss.python.org": 60}
_SOCIAL = {"x.com": 30, "twitter.com": 30, "facebook.com": 25, "instagram.com": 22, "tiktok.com": 18,
           "youtube.com": 40, "linkedin.com": 40, "pinterest.com": 15}
_FARM = re.compile(r"(?:top10|best-?\w*-?reviews|coupon|deals?|answers?\.(?:com|net)|"
                   r"ehow|wikihow|ask\.com|blogspot\.|wordpress\.com|weebly|over-blog)", re.I)


def _registrable(host: str) -> list[str]:
    parts = host.lower().split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


def credibility(url: str, title: str = "") -> dict:
    """{"score": 0-100, "kind": ..., "reasons": [...]} — a transparent prior."""
    host = (urlparse(str(url or "")).hostname or "").lower()
    if not host:
        return {"score": 0, "kind": "unknown", "reasons": ["no host"]}
    cands = _registrable(host)
    for table, kind in ((_DOCS, "documentation"), (_REFERENCE, "reference"), (_NEWS, "news"),
                        (_FORUM, "forum"), (_SOCIAL, "social")):
        for c in cands:
            if c in table:
                return {"score": table[c], "kind": kind, "reasons": [f"{kind} source ({c})"]}
    if _OFFICIAL_TLD.search(host):
        return {"score": 88, "kind": "official", "reasons": ["government or intergovernmental domain"]}
    if _ACADEMIC_TLD.search(host):
        return {"score": 80, "kind": "academic", "reasons": ["academic domain"]}
    score, reasons = 50, ["unrated domain"]
    if host.startswith(("docs.", "developer.", "developers.", "learn.", "support.", "help.")):
        score, reasons = 72, ["vendor documentation subdomain"]
    if _FARM.search(host + " " + str(title or "")):
        score, reasons = 25, ["looks like an aggregator, coupon or content-farm page"]
    if urlparse(str(url)).scheme == "http":
        score -= 5
        reasons.append("not served over HTTPS")
    return {"score": max(0, min(100, score)), "kind": "web", "reasons": reasons}


# ── dates and freshness ─────────────────────────────────────────────────────
_META_DATE = re.compile(
    r'<meta[^>]+(?:property|name|itemprop)=["\'](?:article:published_time|article:modified_time|'
    r'og:updated_time|datePublished|dateModified|date|dc\.date|pubdate|publish-date|'
    r'last-modified)["\'][^>]+content=["\']([^"\']{8,40})["\']', re.I)
_META_DATE_REV = re.compile(
    r'<meta[^>]+content=["\']([^"\']{8,40})["\'][^>]+(?:property|name|itemprop)=["\']'
    r'(?:article:published_time|article:modified_time|datePublished|dateModified|date)["\']', re.I)
_TIME_TAG = re.compile(r'<time[^>]+datetime=["\']([^"\']{8,40})["\']', re.I)
_JSONLD = re.compile(r'"date(?:Published|Modified)"\s*:\s*"([^"]{8,40})"')
_ISO = re.compile(r"(20\d\d|19\d\d)-(\d\d)-(\d\d)")
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
                                        "oct", "nov", "dec"], 1)}
_TEXT_DATE = re.compile(r"\b(?:(\d{1,2})\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
                        r"(?:(\d{1,2}),?\s+)?(20\d\d)\b", re.I)


def _parse_date(text: str):
    m = _ISO.search(text or "")
    if m:
        try:
            return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = _TEXT_DATE.search(text or "")
    if m:
        day = int(m.group(1) or m.group(3) or 1)
        try:
            return _dt.date(int(m.group(4)), _MONTHS[m.group(2)[:3].lower()], day)
        except ValueError:
            return None
    return None


def published_date(html: str = "", text: str = ""):
    """The date a page states for itself, or None. Never guessed from the URL alone."""
    raw = str(html or "")[:400_000]
    for rx in (_META_DATE, _META_DATE_REV, _JSONLD, _TIME_TAG):
        m = rx.search(raw)
        if m:
            d = _parse_date(m.group(1))
            if d:
                return d
    head = "\n".join(str(text or "").splitlines()[:25])
    m = re.search(r"(?:published|updated|posted|last (?:updated|modified)|date)[:\s]+([^\n]{6,40})", head, re.I)
    if m:
        return _parse_date(m.group(1))
    return None


def freshness(date, time_sensitive: bool, today=None) -> str:
    """fresh | dated | stale | unknown. Thresholds are stricter for time-sensitive topics."""
    if date is None:
        return "unknown"
    today = today or _dt.date.today()
    if isinstance(date, str):
        date = _parse_date(date)
        if date is None:
            return "unknown"
    age = (today - date).days
    if age < -2:
        return "unknown"                  # a future date is a parsing problem, not news
    fresh, stale = (30, 365) if time_sensitive else (730, 365 * 6)
    return "fresh" if age <= fresh else ("dated" if age <= stale else "stale")


# ── contradictions ──────────────────────────────────────────────────────────
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:[,\s]\d{3})+|\d+(?:\.\d+)?)\s*(%|percent|million|billion|bn|m|k|"
                  r"usd|\$|rs\.?|pkr|eur|gb|tb|mb|ms|fps|hours?|days?|years?)?", re.I)
_STOP = set("the a an of in on at to for and or is are was were be been by with from as that this it its "
            "has have had not no than more less about over under into per".split())


def _topic(claim: str) -> frozenset:
    words = [w for w in re.findall(r"[a-z؀-ۿ]{3,}", claim.lower()) if w not in _STOP]
    return frozenset(words)


def _numbers(claim: str) -> list[tuple[float, str]]:
    out = []
    for m in _NUM.finditer(claim):
        raw = re.sub(r"[,\s]", "", m.group(1))
        try:
            v = float(raw)
        except ValueError:
            continue
        if 1900 <= v <= 2100 and not m.group(2):
            continue                       # a year is not a quantity
        out.append((v, (m.group(2) or "").lower()))
    return out


def contradictions(findings: list[dict]) -> list[dict]:
    """Pairs of findings from different sources that disagree.

    Each finding: {"n": source number, "claim": str, "stance": str, "subq": id}.
    Two kinds are reported: a finding recorded as "contradicts", and two claims
    about the same thing (most of their content words shared) that give the same
    kind of quantity with values more than 10 % apart."""
    out = []
    for f in findings or []:
        if f.get("stance") == "contradicts":
            out.append({"kind": "stance", "a": f.get("n"), "b": None,
                        "detail": str(f.get("claim") or "")[:240]})
    rows = [(f, _topic(str(f.get("claim") or "")), _numbers(str(f.get("claim") or ""))) for f in findings or []]
    for i in range(len(rows)):
        fa, ta, na = rows[i]
        if not na or not ta:
            continue
        for j in range(i + 1, len(rows)):
            fb, tb, nb = rows[j]
            if not nb or fa.get("n") == fb.get("n") or not tb:
                continue
            overlap = len(ta & tb) / max(1, min(len(ta), len(tb)))
            if overlap < 0.6:
                continue
            for va, ua in na:
                for vb, ub in nb:
                    if ua == ub and max(va, vb) > 0 and abs(va - vb) / max(abs(va), abs(vb)) > 0.10:
                        out.append({"kind": "numbers", "a": fa.get("n"), "b": fb.get("n"),
                                    "detail": f"{va:g}{ua} vs {vb:g}{ub}: "
                                              f"{str(fa.get('claim'))[:110]} | {str(fb.get('claim'))[:110]}"})
                        break
                else:
                    continue
                break
    seen, unique = set(), []
    for c in out:
        k = (c["kind"], c["a"], c["b"], c["detail"][:60])
        if k not in seen:
            seen.add(k)
            unique.append(c)
    return unique[:20]


# ── query reformulation ─────────────────────────────────────────────────────
def reformulate(query: str, time_sensitive: bool = False, technical: bool = False,
                year: int | None = None, limit: int = 3) -> list[str]:
    q = " ".join(str(query or "").split())
    if not q:
        return []
    out = [q]
    year = year or _dt.date.today().year
    core = re.sub(r"^(?:what(?:'s| is| are)|who(?:'s| is)|how (?:do|does|to)|tell me about|find)\s+", "", q,
                  flags=re.I).rstrip("?").strip()
    if time_sensitive and str(year) not in q:
        out.append(f"{core} {year}")
    if technical:
        out.append(f"{core} official documentation")
    words = core.split()
    if 2 <= len(words) <= 6 and '"' not in core:
        out.append(f'"{core}"')
    if core != q:
        out.append(core)
    seen, uniq = set(), []
    for x in out:
        k = x.lower()
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    return uniq[:max(1, limit)]


def jsonld_dates(html: str) -> list[str]:
    """All JSON-LD date fields (for diagnostics)."""
    out = []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', str(html or ""), re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        stack = [data]
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                for k, v in x.items():
                    if k in ("datePublished", "dateModified") and isinstance(v, str):
                        out.append(v)
                    elif isinstance(v, (dict, list)):
                        stack.append(v)
            elif isinstance(x, list):
                stack.extend(x)
    return out
