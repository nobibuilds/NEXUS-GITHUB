"""core/features.py — feature flags for capabilities that are new or experimental.

    enabled("live_page_reading") -> bool

Flags live in config/api_keys.json under plugin_config["features"] and are
changed through memory/config_manager (never by writing the file). A missing
flag takes its default below. Turning one off returns that area to its previous
behaviour without a reinstall:

    live_page_reading   web_search mode live/research/price reads the original
                        pages (core/research/live.py). Off: search-engine
                        summaries, as before 1.1.0.
    research_routing    typed and phone requests get a [RESEARCH POLICY] note when
                        they need LIVE or DEEP research (core/research/router.py).
    duplicate_guard     a repeated identical tool call within seconds is answered
                        from the first execution (core/execution.py).
    report_exports      background reports are also saved as DOCX and PDF.
    action_confirmations  the on-screen CONFIRM / CANCEL banner (core/confirm)
                        before navigation, file changes, messages, shutdown
                        and other actions. Off: every order runs at once.
    smart_autonomous    use command-scoped routine approvals from local owner input.
    operator_missions   enable the Operator page and bounded desktop missions.
"""
from __future__ import annotations

DEFAULTS = {
    "live_page_reading": True,
    "research_routing": True,
    "duplicate_guard": True,
    "report_exports": True,
    "voice_preroll": True,
    "mission_recovery": True,
    "operator_missions": True,
    "hyperdrive": True,
    "site_shortcuts": True,
    "omnivision": True,
    "smart_autonomous": True,
    "action_confirmations": False,
}


def enabled(name: str) -> bool:
    default = DEFAULTS.get(name, False)
    try:
        from memory.config_manager import get_plugin_config
        value = (get_plugin_config("features") or {}).get(name, default)
    except Exception:
        return default
    return bool(value) if isinstance(value, (bool, int)) else default


def snapshot() -> dict:
    return {k: enabled(k) for k in DEFAULTS}
