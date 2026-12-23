"""core/site_logins.py — website sign-ins the user saved, used without the model seeing them.

    find(site)            -> {"name", "url", "username", "password"} or None
    names()               -> the saved site names (no secrets)
    save(name, url, username, password, aliases=())
    remove(name)          -> bool

WHERE THEY LIVE
    plugin_config["site_logins"][<name>] in config/api_keys.json, written only
    through memory/config_manager. A key called "password" is encrypted there
    automatically (DPAPI on Windows, core/privacy.credentials), so the file on
    disk never holds a password in clear text.

WHO SEES WHAT
    The model only ever names a site ("university portal"). browser_control
    looks the entry up here, types the username and password into the page
    itself and answers with the page it reached — never with the password, and
    never with the username either. Passwords are entered by the user in
    tools/save_login.py (a console prompt that does not echo), never spoken or
    typed into the conversation.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

NAMESPACE = "site_logins"


def _key(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", str(text or "").lower()).split())


def _host(url: str) -> str:
    try:
        u = url if "://" in url else "https://" + url
        host = (urlparse(u).hostname or "").lower()
    except Exception:
        return ""
    return host[4:] if host.startswith("www.") else host


def _entries() -> dict:
    try:
        from memory.config_manager import get_plugin_config
        data = get_plugin_config(NAMESPACE)
    except Exception as e:
        print(f"[SiteLogins] could not read saved logins: {type(e).__name__}")
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)}


BAHRIA = "https://cms.bahria.edu.pk/Logins/Student/Login.aspx"


def campus_enabled():
    return _entries().get("LMS", {}).get("campus_auto") is True


def save_campus(enrollment, password, institute):
    from memory.config_manager import save_plugin_config
    from core.site_shortcuts import portal_url
    if portal_url() != BAHRIA or not enrollment or not password or not institute:
        raise ValueError("Check the Bahria shortcut and student details")
    save_plugin_config(NAMESPACE, {"LMS": {
        "url": BAHRIA, "enrollment_secret": enrollment, "password": password,
        "institute": institute, "campus_auto": True,
    }})


def names() -> list[str]:
    return sorted(_entries())


_FILLER = {"my", "the", "a", "an", "login", "log", "in", "sign", "signin", "into", "to",
           "account", "site", "website", "page", "portal", "open", "and", "on", "mera", "meri"}


def _words(text: str) -> set[str]:
    return {w for w in _key(text).split() if w not in _FILLER}


def find(site: str) -> dict | None:
    """The saved entry that best matches what the user called the site.

    Exact name or alias first, then the site's web address, then shared words
    ("uni portal" finds "university portal" only through an alias; "lms" finds
    an entry named "LMS"). One saved entry and a request that names nothing
    specific ("log in to my portal") returns that one entry."""
    entries = _entries()
    if not entries:
        return None
    want = _key(site)
    want_host = _host(site) if "." in str(site or "") else ""

    def pack(name: str, e: dict) -> dict:
        return {"name": name, "url": str(e.get("url") or ""),
                "username": str(e.get("enrollment_secret") or e.get("username") or ""),
                **({"institute": e.get("institute")} if "enrollment_secret" in e else {}),
                "password": str(e.get("password") or "")}

    for name, e in entries.items():
        keys = {_key(name)} | {_key(a) for a in (e.get("aliases") or []) if a}
        if want and want in keys:
            return pack(name, e)
    if want_host:
        for name, e in entries.items():
            h = _host(str(e.get("url") or ""))
            if h and (h == want_host or h.endswith("." + want_host) or want_host.endswith("." + h)):
                return pack(name, e)
    ww = _words(site)
    best, score = None, 0
    for name, e in entries.items():
        keys = _words(name)
        for a in (e.get("aliases") or []):
            keys |= _words(a)
        keys |= set(_host(str(e.get("url") or "")).split("."))
        s = len(ww & keys)
        if s > score:
            best, score = (name, e), s
    if best:
        return pack(*best)
    if len(entries) == 1 and not ww:
        name, e = next(iter(entries.items()))
        return pack(name, e)
    return None


def save(name: str, url: str, username: str, password: str, aliases=()) -> None:
    name = " ".join(str(name or "").split())
    if not name or not url or not username or not password:
        raise ValueError("name, web address, username and password are all needed")
    from memory.config_manager import save_plugin_config
    save_plugin_config(NAMESPACE, {name: {
        "url": url.strip(),
        "username": username,
        "password": password,
        "aliases": [a.strip() for a in aliases if a and a.strip()],
    }})


def remove(name: str) -> bool:
    from memory import config_manager as cm

    @cm._locked
    def _do() -> bool:
        data = cm._read_for_write()
        pc = data.get("plugin_config")
        block = pc.get(NAMESPACE) if isinstance(pc, dict) else None
        if not isinstance(block, dict):
            return False
        hit = next((k for k in block if _key(k) == _key(name)), None)
        if hit is None:
            return False
        del block[hit]
        cm._write_config(data)
        return True
    return _do()
