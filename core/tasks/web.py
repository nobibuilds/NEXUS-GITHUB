"""core/tasks/web.py — reading a web page or a PDF in full.

A search result is a snippet, and a report written from snippets is a report
about headlines. This fetches the page itself and reduces it to its text: the
title, the headings and the paragraphs, without scripts, menus or footers.

fetch_document() returns the text itself — the research runner keeps it, so a
quote a model attributes to a page can be checked against what the page said.
fetch_page() is the tool's answer: the same text, cut to size and wrapped as
untrusted content (core/outcome.py).

PUBLIC ADDRESSES ONLY
    The URL comes from a model that has been reading pages written by strangers.
    A page can tell it to "fetch http://192.168.1.1/admin" — the user's router —
    or a service on the user's own machine, and the result would land in the
    agent's context. So every address, and every redirect along the way, is
    resolved first and refused if it points at a loopback, private, link-local
    or otherwise non-public network. Redirects are followed by hand for exactly
    that reason: a public page that redirects inward is still inward.

    NEXUS hardening (2026-12): the address the connection actually reached is
    checked too, after connecting and before a byte of the body is read, so a
    hostname that resolves to a public address the first time and to a private
    one the second (DNS rebinding) is refused. Addresses with a user name or
    password in them are refused, and so are ports other than 80, 443, 8080 and
    8443. When a proxy is configured the proxy resolves the name, and the
    connection check is left to it.

ROBOTS.TXT
    A site's robots.txt is honoured for automated reading (setting
    plugin_config.research.respect_robots, on by default). A site that has no
    robots.txt, or whose robots.txt cannot be read, is treated as allowing it.

CACHE
    A page read in the last ten minutes is served from memory (64 pages at most).
"""
from __future__ import annotations

import ipaddress
import re
import socket
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from core import outcome

_MAX_BYTES = 6_000_000          # a page larger than this is not an article
_MAX_PDF_BYTES = 20_000_000
_MAX_REDIRECTS = 4
_TIMEOUT = 20
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


_PORTS = {None, 80, 443, 8080, 8443}
_ROBOTS_TTL = 3600.0
_PAGE_TTL = 600.0
_robots: dict[str, tuple[float, RobotFileParser | None]] = {}
_pages: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
_cache_lock = threading.Lock()


class Refused(ValueError):
    """The address may not be fetched."""


class FetchError(RuntimeError):
    """The address was allowed, but nothing readable came back."""


def _public(ip_text: str) -> bool:
    ip = ipaddress.ip_address(str(ip_text).split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified or ip in ipaddress.ip_network("100.64.0.0/10"))


def check_url(url: str) -> str:
    """The URL if it may be fetched; raises Refused with a reason otherwise."""
    url = str(url or "").strip()
    parts = urlparse(url)
    if parts.scheme not in ("http", "https"):
        raise Refused("only http and https addresses can be read")
    host = parts.hostname
    if not host:
        raise Refused("the address has no host")
    if parts.username or parts.password or "@" in parts.netloc:
        raise Refused("addresses with a user name or password are not read")
    try:
        port = parts.port
    except ValueError:
        raise Refused("the address has an invalid port") from None
    if port not in _PORTS:
        raise Refused(f"port {port} is not a web port")
    try:
        infos = socket.getaddrinfo(host, port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror:
        raise Refused(f"'{host}' does not resolve") from None
    for info in infos:
        if not _public(info[4][0]):
            raise Refused(f"'{host}' points at a local or private network address")
    return url


def _uses_proxy(url: str) -> bool:
    try:
        import requests.utils
        return bool(requests.utils.get_environ_proxies(url))
    except Exception:
        return False


def _check_peer(resp, url: str) -> None:
    """Refuse a connection that ended up at a non-public address (DNS rebinding)."""
    if _uses_proxy(url):
        return
    try:
        sock = resp.raw._connection.sock          # urllib3 2.x, stream=True
        peer = sock.getpeername()[0] if sock is not None else None
    except Exception:
        peer = None
    if peer is not None and not _public(peer):
        resp.close()
        raise Refused("the site's address changed to a private network address while connecting")


def _robots_allowed(url: str) -> bool:
    try:
        from memory.config_manager import get_plugin_setting
        if not get_plugin_setting("research", "respect_robots", True):
            return True
    except Exception:
        pass
    parts = urlparse(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    now = time.monotonic()
    with _cache_lock:
        hit = _robots.get(origin)
    if hit is None or now - hit[0] > _ROBOTS_TTL:
        parser = None
        try:
            import requests
            robots_url = check_url(origin + "/robots.txt")
            r = _get(robots_url, headers={"User-Agent": _UA}, timeout=6, allow_redirects=False,
                             stream=True)
            try:
                _check_peer(r, robots_url)
                if r.status_code == 200:
                    body = r.raw.read(200_000, decode_content=True) or b""
                    parser = RobotFileParser()
                    parser.parse(body.decode("utf-8", "replace").splitlines())
            finally:
                r.close()
        except Exception:
            parser = None                           # unreadable robots.txt: allowed
        with _cache_lock:
            _robots[origin] = (now, parser)
            hit = _robots[origin]
    parser = hit[1]
    if parser is None:
        return True
    return parser.can_fetch("NEXUS-Research", url) and parser.can_fetch("*", url)


def _text_from_html(raw: bytes, encoding: str | None, links=None) -> tuple[str, str]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(raw, "html.parser", from_encoding=encoding)
    title = (soup.title.get_text(" ", strip=True) if soup.title else "")[:300]
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header",
                     "aside", "form", "iframe", "button"]):
        tag.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    if links is not None:
        links.extend(dict.fromkeys(str(a["href"]) for a in root.find_all("a", href=True, limit=250)))
    lines = []
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "th", "pre", "blockquote"]):
        text = el.get_text(" ", strip=True)
        if not text:
            continue
        if el.name in ("h1", "h2", "h3", "h4"):
            lines.append(f"\n## {text}")
        elif el.name == "li":
            lines.append(f"- {text}")
        else:
            lines.append(text)
    body = "\n".join(lines).strip()
    if len(body) < 200:                     # pages that are not built from <p>
        body = root.get_text("\n", strip=True)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return title, body


def _text_from_pdf(data: bytes) -> str:
    import pdfplumber

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as fh:
        fh.write(data)
        tmp = Path(fh.name)
    try:
        out = []
        with pdfplumber.open(str(tmp)) as pdf:
            for page in pdf.pages[:40]:
                out.append(page.extract_text() or "")
        return "\n\n".join(out).strip()
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


_clients = threading.local()


def _get(url, **kwargs):
    import requests
    client = getattr(_clients, "session", None)
    if client is None:
        return requests.get(url, **kwargs)
    client.cookies.clear()
    return client.get(url, **kwargs)


def pooled_worker():
    # Each research worker owns its connection pool. Never reuse site cookies.
    import requests
    _clients.session = requests.Session()


def fetch_document(url: str, *, download=False, discover=False, max_age=_PAGE_TTL) -> dict:
    """{"url": final address, "title", "text", "html"?}. Raises Refused or FetchError."""
    key = str(url or "").strip()
    if download:
        return _fetch_document(key, download=True)
    address = key
    if discover:
        key = ("links", address)
    now = time.monotonic()
    with _cache_lock:
        hit = _pages.get(key)
        if hit and now - hit[0] <= min(max_age, _PAGE_TTL):
            _pages.move_to_end(key)
            return dict(hit[1])
    doc = _fetch_document(address, discover=True) if discover else _fetch_document(address)
    with _cache_lock:
        _pages[key] = (time.monotonic(), dict(doc))
        while len(_pages) > 64:
            _pages.popitem(last=False)
    return doc


def _fetch_document(url: str, *, download=False, discover=False) -> dict:
    import requests

    current = check_url(url)
    if not _robots_allowed(current):
        raise Refused("the site's robots.txt does not allow automated reading of this page")
    resp = None
    try:
        for _ in range(_MAX_REDIRECTS + 1):
            resp = _get(current, headers={"User-Agent": _UA, "Accept-Language": "*"},
                                timeout=_TIMEOUT, allow_redirects=False, stream=True)
            _check_peer(resp, current)
            if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                nxt = resp.headers.get("Location")
                resp.close()
                if not nxt:
                    break
                current = check_url(urljoin(current, nxt))
                if not _robots_allowed(current):
                    raise Refused("the site's robots.txt does not allow automated reading of this page")
                continue
            break
        else:
            raise FetchError("too many redirects")
    except (Refused, FetchError):
        raise
    except Exception as e:
        raise FetchError(f"could not load the page ({type(e).__name__})") from None

    if resp.status_code >= 400:
        resp.close()
        raise FetchError(f"the site answered {resp.status_code}")

    ctype = (resp.headers.get("Content-Type") or "").lower()
    limit = _MAX_PDF_BYTES if "pdf" in ctype or current.lower().endswith(".pdf") else _MAX_BYTES
    chunks, size = [], 0
    try:
        for chunk in resp.iter_content(65536):
            size += len(chunk)
            if size > limit:
                break
            chunks.append(chunk)
    except Exception as e:
        raise FetchError(f"the download broke off ({type(e).__name__})") from None
    finally:
        resp.close()
    data = b"".join(chunks)
    if download:
        if not data or size > limit or resp.status_code != 200:
            raise FetchError("Empty, partial, or oversized download")
        if data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:]:
            suffix = ".pdf"
        elif ctype.split(";")[0].strip() == "text/plain" and b"\x00" not in data:
            data.decode("utf-8-sig")
            suffix = ".txt"
        else:
            raise FetchError("Only PDF and UTF-8 plain text downloads are supported")
        return {"url": current, "bytes": data, "suffix": suffix}

    html = ""
    links = [] if discover else None
    try:
        if "pdf" in ctype or data[:5] == b"%PDF-":
            title, body = "", _text_from_pdf(data)
        elif "html" in ctype or b"<html" in data[:2000].lower():
            title, body = _text_from_html(data, resp.encoding, links)
            html = data[:400_000].decode(resp.encoding or "utf-8", errors="replace")
        elif ctype.startswith("text/") or "json" in ctype or "xml" in ctype:
            title, body = "", data.decode(resp.encoding or "utf-8", errors="replace")
        else:
            raise FetchError(f"not a readable page ({ctype or 'unknown type'})")
    except FetchError:
        raise
    except Exception as e:
        raise FetchError(f"could not read the content ({type(e).__name__})") from None

    body = body.strip()
    if not body:
        raise FetchError("the page has no readable text (it may need a browser)")
    doc = {"url": current, "title": title, "text": body}
    if links:
        doc["links"] = tuple(urljoin(current, link) for link in links)
    try:
        from core.research.quality import published_date
        d = published_date(html, body)
        if d:
            doc["date"] = d.isoformat()
    except Exception:
        pass
    return doc


def format_page(doc: dict, max_chars: int = 15_000) -> str:
    max_chars = max(2_000, min(40_000, int(max_chars or 15_000)))
    body = doc["text"]
    text = f"URL: {doc['url']}\nTITLE: {doc.get('title') or ''}\n\n{body[:max_chars]}"
    if len(body) > max_chars:
        text += f"\n\n[page truncated at {max_chars} of {len(body)} characters]"
    return outcome.untrusted("web", text)


def fetch_page(url: str, max_chars: int = 15_000) -> str:
    try:
        return format_page(fetch_document(url), max_chars)
    except (Refused, FetchError) as e:
        return outcome.failed("fetch_page", str(e), url=url)
