"""tools/save_login.py — save, list or remove a website sign-in for NEXUS.

    NEXUS_SAVE_LOGIN.bat                      (asks for everything)
    python -X utf8 tools/save_login.py --site "university portal" --url https://portal.example.edu
    python -X utf8 tools/save_login.py --list
    python -X utf8 tools/save_login.py --remove "university portal"

The password is typed here, without being shown, and stored encrypted for this
Windows account (core/site_logins). It is never spoken, never sent to the AI
model and never written to the logs. NEXUS uses it when you say, for example,
"open my university portal and log in".
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _ask(prompt: str, default: str = "") -> str:
    shown = f"{prompt} [{default}]: " if default else f"{prompt}: "
    value = input(shown).strip()
    return value or default


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Save a website sign-in for NEXUS.")
    ap.add_argument("--site", default="", help="what you call it, e.g. 'university portal'")
    ap.add_argument("--url", default="", help="the sign-in page's web address")
    ap.add_argument("--list", action="store_true", help="list saved sites (no passwords)")
    ap.add_argument("--remove", default="", metavar="SITE", help="forget a saved site")
    args = ap.parse_args(argv)

    from core import site_logins

    if args.list:
        saved = site_logins.names()
        print("Saved sign-ins: " + (", ".join(saved) if saved else "none"))
        return 0
    if args.remove:
        ok = site_logins.remove(args.remove)
        print(f"Removed '{args.remove}'." if ok else f"No saved sign-in called '{args.remove}'.")
        return 0 if ok else 1

    print("NEXUS - save a website sign-in")
    print("The password is stored encrypted for this Windows account and is never")
    print("shown to the AI or written to logs.\n")
    try:
        site = _ask("Name for this site (what you will say, e.g. university portal)", args.site)
        url = _ask("Sign-in page address (e.g. https://portal.myuni.edu.pk)", args.url)
        user = _ask("Username / student ID / email")
        pw = getpass.getpass("Password (not shown while typing): ")
        pw2 = getpass.getpass("Password again: ")
        campus = site.casefold() == "lms" and url == site_logins.BAHRIA
        if campus:
            current = site_logins.find("LMS") or {}
            institute = _ask("Student institute as listed on the sign-in page", current.get("institute", ""))
        else:
            extra = _ask("Other names for it, comma separated (optional, e.g. lms, uni portal)")
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled. Nothing was saved.")
        return 1
    if pw != pw2:
        print("The two passwords differ. Nothing was saved.")
        return 1
    if not (site and url and user and pw):
        print("Name, address, username and password are all needed. Nothing was saved.")
        return 1
    if "://" not in url:
        url = "https://" + url
    try:
        if campus:
            from memory.config_manager import save_plugin_config
            if not institute:
                print("An institute is required. Nothing was saved.")
                return 1
            save_plugin_config("site_shortcuts", {"lms": url})
            site_logins.save_campus(user, pw, institute)
        else:
            site_logins.save(site, url, user, pw,
                             aliases=[a for a in extra.split(",") if a.strip()])
    except Exception as e:
        print(f"Could not save it: {type(e).__name__}: {e}")
        return 1
    found = site_logins.find(site)
    if not found or found.get("password") != pw:
        print("It was written but could not be read back. Try again or run NEXUS_REPAIR.bat.")
        return 1
    spoken = site[3:] if site.lower().startswith("my ") else site
    print(f"\nSaved '{site}'. Say \"open my {spoken} and log in\" to NEXUS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
