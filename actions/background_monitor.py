"""
BackgroundMonitor — user-configured topic watching.
Checks DDG news once per day per topic; alerts JARVIS when a new headline appears.
No crypto, no finance, no uninvited tracking.
"""
import hashlib
from memory import memory_manager as memory
import re
from datetime import datetime


# ── Blocked categories (never monitor regardless of what user says) ────────────

_BLOCKED = {
    # Brand / asset names — spelled the same in every language
    "bitcoin", "ethereum", "dogecoin", "solana", "binance",
    "nft", "blockchain", "defi", "altcoin", "memecoin", "coin", "token",
    # spellings of the "crypto" root across different languages
    "crypto", "kripto", "cripto", "krypto", "крипто", "仮想通貨", "暗号資産",
    "cryptocurrency",
}

def _is_blocked(topic: str) -> bool:
    t = topic.lower()
    return any(word in t for word in _BLOCKED)


# ── Slug / hash helpers ────────────────────────────────────────────────────────

def _slug(topic: str) -> str:
    # Keep old ASCII keys readable, but never collapse Urdu topics to "".
    key = re.sub(r"[^a-z0-9]+", "_", topic.casefold().strip()).strip("_")
    if not key or len(key) > 40 or not topic.isascii():
        return _title_hash(topic.casefold())
    return key


def _title_hash(title: str) -> str:
    return hashlib.md5(title.encode("utf-8", errors="ignore")).hexdigest()[:12]


# ── Memory I/O ─────────────────────────────────────────────────────────────────

def _load() -> dict:
    topics = memory.load_memory().get("monitors", {})
    if not isinstance(topics, dict) or not all(isinstance(v, dict) for v in topics.values()):
        raise ValueError("Invalid monitor records, no changes made")
    return topics


def _save(monitors: dict) -> None:
    # Caller holds the shared memory lock across read, modify and atomic replace.
    data = memory.load_memory()
    data["monitors"] = monitors
    memory.save_memory(data)
    if _load() != monitors:
        raise OSError("Topic change could not be verified")


def add_monitor(topic: str) -> str:
    topic = topic.strip()
    if not topic:
        return "Please specify a topic to monitor."
    if _is_blocked(topic):
        return "I don't monitor crypto or financial topics."
    with memory._lock:
        monitors = _load()
        if any(v.get("topic", "").casefold() == topic.casefold() for v in monitors.values()):
            return f"Already monitoring: {topic}"
        slug = _slug(topic)
        if slug in monitors:
            slug = _title_hash(topic.casefold())
        monitors[slug] = {"topic": topic, "added": datetime.now().strftime("%Y-%m-%d"),
                          "last_check": "", "last_hash": ""}
        _save(monitors)
    return f"Now monitoring: {topic}"


def remove_monitor(topic: str) -> str:
    name = topic.strip().casefold()
    if not name:
        return "Please specify a topic to remove."
    with memory._lock:
        monitors = _load()
        labels = {k: v.get("topic", k).casefold() for k, v in monitors.items()}
        matches = [k for k, label in labels.items() if label == name]
        if not matches:
            matches = [k for k, label in labels.items() if name in label]
        if len(matches) > 1:
            return "Multiple topics match. Supply the full topic name."
        if not matches:
            return f"Not found in monitored topics: {topic}"
        key = matches[0]
        label = monitors.pop(key).get("topic", key)
        _save(monitors)
    return f"Stopped monitoring: {label}"


def list_monitors() -> list[str]:
    return [v.get("topic", k) for k, v in _load().items()]


def check_all() -> list[str]:
    """
    Run all pending topic checks (once per day per topic).
    Returns a list of [MONITOR_ALERT] strings — empty if nothing new.
    """
    from actions.web_search import _ddg_news

    monitors = _load()
    if not monitors:
        return []

    today   = datetime.now().strftime("%Y-%m-%d")
    alerts  = []
    changed = {}

    for slug, data in monitors.items():
        if data.get("last_check") == today:
            continue                     # already checked today

        topic = data.get("topic", slug)
        try:
            results = _ddg_news(topic, max_results=5)
            if not results:
                monitors[slug]["last_check"] = today
                changed[slug] = None
                continue

            top   = results[0]
            title = top.get("title", "").strip()
            if not title:
                continue

            h = _title_hash(title)
            monitors[slug]["last_check"] = today
            changed[slug] = None

            if h == data.get("last_hash"):
                continue                 # same headline as last check — no alert

            monitors[slug]["last_hash"] = h

            snippet = top.get("snippet", "")[:150]
            source  = top.get("source", "")
            parts   = [f"[MONITOR_ALERT] {topic}", f"Headline: {title}"]
            if snippet:
                parts.append(snippet)
            if source:
                parts.append(f"Source: {source}")
            changed[slug] = "\n".join(parts)

        except Exception as e:
            print(f"[Monitor] ⚠️ Check failed for '{topic}': {e}")

    if changed:
        # The network request can outlive a user's edits. Never replace a newer list.
        with memory._lock:
            current = _load()
            for slug, alert in changed.items():
                entry = current.get(slug)
                if not entry or entry.get("topic") != monitors[slug].get("topic") or entry.get("last_check") == today:
                    continue
                entry.update(monitors[slug])
                if alert:
                    alerts.append(alert)
            _save(current)

    return alerts
