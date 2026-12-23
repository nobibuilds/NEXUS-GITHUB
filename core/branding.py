"""Public product identity. Protocol keys and existing storage names are independent."""
import re

NAME = "NEXUS"
FULL_NAME = "Neural Executive & Universal System"
PROJECT_FOLDER = f"{NAME} Projects"
WORDMARK = " ".join(NAME)
TITLE = f"{NAME} — Command center"
REMOTE = f"{NAME} Remote"
WAKE = f"Hey {NAME.title()}"
ABOUT = (f"{NAME} · {FULL_NAME}\n\n"
         "Derived from MARK 58 by FatihMakes (Mark LVIII), licensed under CC BY-NC 4.0.\n"
         "https://github.com/FatihMakes/Mark-LVIII\n"
         "Bundled model licenses and notices are in the models directory.")


def display_name(value=None):
    """Migrate obsolete defaults only at display time. Keep personal names intact."""
    text = str(value or "").strip()
    key = re.sub(r"[\s._-]+", "", text).casefold()
    return NAME if key in ("", "nexus", "jarvis", "marklviii", "mark58", "torvis") else text


def hud_label(connected, state):
    """Connection health is separate from mic, speech and tool activity."""
    status = "ERROR" if state == "Error" else "ONLINE" if connected else "OFFLINE"
    return f"{NAME} • {status}"
