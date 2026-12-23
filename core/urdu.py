"""core/urdu.py — speak Urdu back when the user speaks Urdu or Roman Urdu.

    script(text)              "urdu" | "arabic" | "devanagari" | "latin" | ""
    is_roman_urdu(text)       Urdu written in Latin letters ("kya haal hai")
    wants_urdu(text, heard)   should this turn be answered in Urdu?
    turn_note(text, heard)    the one-line [LANGUAGE: URDU] note for the model, or ""
    speaks_urdu_script(text)  the reply is in Urdu script, so only an Urdu voice can read it
    settings()                plugin_config["urdu_voice"] merged over DEFAULTS

WHY THIS EXISTS
    Gemini Live already speaks Urdu (the Live API lists `ur` among its
    languages and native-audio models pick the language by themselves), and the
    prompt's [LANGUAGE] rule says "answer in the language of the last message".
    Two things still went wrong for an Urdu speaker:

      * Roman Urdu ("screen pe kya hai") is Latin text. To a language guesser it
        is not Urdu at all, and models answer it in English about half the time.
      * Spoken Urdu and spoken Hindi are the same sounds. Whisper (local
        pipeline) and Live's input transcription often write Urdu speech in
        Devanagari as "Hindi", and the answer then comes back in Hindi
        vocabulary, or in English.

    So NEXUS decides "this turn is Urdu" itself, with a small, testable rule,
    and says so to the model in a note. The local pipeline also uses the answer
    to pick a voice that can read Urdu script (providers/tts_urdu.py), because
    Piper has no Urdu voice and the English system voices read Urdu as silence.

THE ROMAN URDU RULE
    A list of Urdu function words and very common verbs/pronouns that are NOT
    English words. Words that are also English ("main", "is", "to", "me", "us",
    "par", "do", "hi", "he", "so", "the") are left out on purpose. A message is
    Roman Urdu when at least two listed words appear and they are at least a
    quarter of its words, or when a short message (1-3 words) is made of them
    ("shukriya", "theek hai").
"""
from __future__ import annotations

import re

NAMESPACE = "urdu_voice"

DEFAULTS = {
    "enabled": True,              # answer Urdu/Roman Urdu in Urdu
    "treat_hindi_as_urdu": True,  # speech recognised as Hindi is answered in Urdu
    # Local pipeline only: the neural Urdu voice used for Urdu replies.
    # ur-PK-AsadNeural (male) or ur-PK-UzmaNeural (female).
    "edge_voice": "ur-PK-AsadNeural",
    "edge_rate": "+0%",
    # Order of Urdu voices to try in the local pipeline.
    "engines": ["elevenlabs", "edge"],
}

_ROMAN = frozenset("""
hai hain hy hae haan han hn nahi nahin nai nhi nahi mat kya kia kyaa kyun kyon kiun kaise kaisay kese kaisa kaisi
kab kahan kahaan kidhar idhar udhar yahan wahan karo kro kar kardo kar do karna krna karein karen kariye kijiye
mujhe mujhy mujhko muje tum tumhara tumhari tumhe tumhein aap ap apka apki apke apna apni apne mera meri mere
hum hamara hamari humein hume yeh ye yih woh wo wohi yehi kuch kuchh sab bohat bohot bahut bht acha achha
accha theek thik thek bhai yaar yar bata batao btao bataiye dikhao dikha chalao chala kholo khol bhejo bhej
bhejdo suno sunao samjhao samjha parho padho likho likh abhi aaj kal phir lekin magar aur ka ki ke ko se mein
mai hoon hun hu tha thi raha rahi rahe gaya gayi gaye wala wali wale sakta sakti sakte chahiye chahye zara
jaldi shukriya meharbani ji jee haanji koi kaun kon kitna kitni kitne kyunke kyunki agar jab sirf bilkul
khulasa matlab masla bolo bol kaho baje bje aaunga aunga jaunga jaaunga karunga krunga dena dedo de lena ledo milo milna chal chalo galti ghalti dekho dekh lagao lagado hogaya hogya hojaye hoga hogi ho ga
""".split())
# Single words that settle it on their own in a 1-3 word message.
_STRONG = frozenset("""
shukriya meharbani theek thik bilkul acha achha accha haanji nahi nahin kya kyun kaise batao btao suno samjhao
khulasa jaldi zara bhejo bhejdo chalao kholo
""".split())
_WORD = re.compile(r"[a-z']+")

# Letters only Urdu (and close relatives) use, never standard Arabic.
_URDU_ONLY = set("ٹڈڑںےۓہھگچپژکی")
_ARABIC_BLOCK = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")


def settings() -> dict:
    out = dict(DEFAULTS)
    try:
        from memory.config_manager import get_plugin_config
        stored = get_plugin_config(NAMESPACE) or {}
        out.update({k: v for k, v in stored.items() if k in DEFAULTS})
    except Exception:
        pass
    return out


def script(text: str) -> str:
    """The dominant script of `text`'s letters."""
    t = str(text or "")
    arabic = len(_ARABIC_BLOCK.findall(t))
    deva = len(_DEVANAGARI.findall(t))
    latin = len(_LATIN.findall(t))
    total = arabic + deva + latin
    if not total:
        return ""
    if arabic >= deva and arabic >= latin:
        return "urdu" if any(ch in _URDU_ONLY for ch in t) else "arabic"
    if deva >= latin:
        return "devanagari"
    return "latin"


def is_roman_urdu(text: str) -> bool:
    words = _WORD.findall(str(text or "").lower())
    if not words:
        return False
    hits = [w for w in words if w in _ROMAN]
    if len(words) <= 3:
        return bool(set(words) & _STRONG) or (len(hits) >= 2 and len(hits) == len(words))
    return len(hits) >= 2 and len(hits) / len(words) >= 0.25


def wants_urdu(text: str, heard: str = "", cfg: dict | None = None) -> bool:
    """Should this turn be answered in Urdu?

    `heard` is the language code speech recognition reported ("ur", "hi", ...),
    empty for typed text."""
    cfg = cfg or settings()
    if not cfg.get("enabled", True):
        return False
    s = script(text)
    if s == "urdu":
        return True
    code = str(heard or "").lower().split("-")[0]
    if code == "ur":
        return True
    if s == "devanagari" or code == "hi":
        return bool(cfg.get("treat_hindi_as_urdu", True))
    if s == "latin":
        return is_roman_urdu(text)
    return False


def turn_note(text: str, heard: str = "", cfg: dict | None = None) -> str:
    if not wants_urdu(text, heard, cfg):
        return ""
    return ("[LANGUAGE: URDU] The user spoke Urdu (or Roman Urdu). Reply in natural Pakistani Urdu, "
            "not Hindi vocabulary and not English (technical words such as file names, app names and "
            "error codes stay as they are). Write the reply in Urdu script (اردو), not Roman Urdu and not "
            "Devanagari, so the Urdu voice can read it aloud.")


def speaks_urdu_script(text: str) -> bool:
    """The reply text is Urdu script — only an Urdu-capable voice can say it."""
    return script(text) == "urdu"
