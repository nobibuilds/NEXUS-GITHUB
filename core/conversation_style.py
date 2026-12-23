"""Conversation preferences shared by the native editor and both engines."""
from memory.config_manager import load_api_keys

STYLES = {
    "Professional": "Use concise, professional, conversational replies.",
    "Friendly": "Speak warmly and naturally. Keep replies brief.",
    "Technical": "Use precise technical vocabulary. Lead with the answer.",
}
LANGUAGES = ("Automatic", "English", "Urdu")


def preferences():
    cfg = load_api_keys()
    style = cfg.get("conversation_style")
    language = cfg.get("conversation_language")
    return (style if style in STYLES else "Professional",
            language if language in LANGUAGES else "Automatic")


def instruction():
    style, language = preferences()
    language_rule = ("Follow the user's language, including English or Urdu."
                     if language == "Automatic" else
                     f"The user explicitly requests replies in {language} unless they ask to switch.")
    return STYLES[style] + " " + language_rule
