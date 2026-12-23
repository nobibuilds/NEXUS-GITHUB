"""Local navigation aliases, independent of saved sign-ins."""
import re
from urllib.parse import urlsplit

_CHROME = r"(?:google )?chrome"
_SITE = r"(?:(?:my|the|mera|meri) )?lms(?: (?:login page|portal|page|ka page))?"
_OPEN = r"(?:open|launch|go to|visit|navigate to)"
_REQUEST = re.compile(
    rf"(?:please )?(?:(?:{_OPEN} {_CHROME} (?:and then |and |then )?)?"
    rf"{_OPEN} {_SITE}(?: (?:in|on|using) {_CHROME})?"
    rf"|(?:{_CHROME} (?:khol ?(?:kar|ke)|mein|me|pe|par) )?{_SITE} "
    rf"(?:kholo|khol ?do|open karo)(?: {_CHROME} (?:mein|me|pe|par))?)"
)


def portal_intent(text):
    low = " ".join(str(text).casefold().replace(",", " ").strip(" .!।").split())
    low = low.removeprefix("nexus ")
    low = re.sub(r"\b(?:l[ .]*m[ .]*s|एल ?एम ?एस|ایل ?ایم ?ایس)\b", "lms", low)
    if "lms" not in low:
        return ""
    intent = "default"
    if re.fullmatch(r"(?:log ?in|sign ?in) (?:to |into )?(?:my )?lms(?: in chrome)?|lms (?:mein |pe )?(?:login|sign in) karo", low):
        low, intent = "open lms", "login"
    elif re.search(r" (?:and (?:log ?in|sign ?in)|aur login karo)$", low):
        low, intent = re.sub(r" (?:and (?:log ?in|sign ?in)|aur login karo)$", "", low), "login"
    elif re.search(r" (?:only|without (?:logging|signing) in|manually)$", low):
        low, intent = re.sub(r" (?:only|without (?:logging|signing) in|manually)$", "", low), "manual"
    elif "login page" in low:
        intent = "manual"
    for word, alias in (("क्रोम", "chrome"), ("खोल कर", "khol kar"), ("खोलकर", "kholkar"),
                        ("खोलो", "kholo"), ("کروم", "chrome"), ("کھول کر", "khol kar"),
                        ("کھولو", "kholo")):
        low = low.replace(word, alias)
    from core import features
    return intent if _REQUEST.fullmatch(low) and features.enabled("site_shortcuts") else ""


def portal_request(text):
    return bool(portal_intent(text))


def wants_login(text):
    from core import site_logins
    intent = portal_intent(text)
    return intent == "login" or (intent == "default" and site_logins.campus_enabled())


def portal_url():
    from memory.config_manager import get_plugin_setting
    from core.permissions import risky_url
    url = str(get_plugin_setting("site_shortcuts", "lms", "") or "").strip()
    if not url or risky_url(url) or re.search(r"[\s\\]", url):
        return ""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.query or parts.fragment or "@" in parts.netloc:
        return ""
    return url
