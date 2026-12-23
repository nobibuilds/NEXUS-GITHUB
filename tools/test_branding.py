"""Regression checks for visible product names, without reading private settings."""
import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from core import branding, edition, wake_word
from memory import config_manager as cfg

ROOT = Path(__file__).resolve().parents[1]
OLD = re.compile(r"(?i)\b(?:j[. ]?a[. ]?r[. ]?v[. ]?i[. ]?s|mark[\s_-]*(?:lviii|58)|torvis)\b")


class Branding(unittest.TestCase):
    def test_legacy_defaults_do_not_rewrite_settings(self):
        for old in ("Jarvis", "J.A.R.V.I.S.", "Mark  LVIII", "MARK-LVIII", "MARK 58", "Torvis", "", None):
            profile = {"assistant_name":old}
            with patch.object(cfg, "load_api_keys",return_value=profile):
                self.assertEqual(cfg.get_assistant_name(),branding.NAME)
                self.assertEqual(edition.name(),branding.NAME)
                self.assertEqual(profile["assistant_name"],old)
        self.assertEqual(branding.display_name("Alex"),"Alex")
        self.assertIn("FatihMakes",branding.ABOUT)
        self.assertIn("CC BY-NC 4.0",branding.ABOUT)

    def test_wake(self):
        if sys.platform == "win32":
            self.assertEqual(wake_word.WAKE_PHRASE,"Hey Nexus")
        self.assertIn(branding.WAKE,(ROOT/"core/windows_wake.ps1").read_text("utf8"))

    def test_remote_brand(self):
        remote = ROOT/"remote/static"
        manifest = json.loads((remote/"manifest.webmanifest").read_text("utf8"))
        self.assertEqual(manifest["name"],branding.REMOTE)
        self.assertEqual(manifest["short_name"],branding.NAME)
        for f in remote.rglob("*"):
            if f.suffix in {".html",".js",".css",".svg",".webmanifest"}:
                self.assertNotRegex(f.read_text("utf8"), OLD)
        for f in (ROOT/"dashboard/static").glob("*.html"):
            visible = re.sub(r"<script\b.*?</script>", "", f.read_text("utf8"), flags=re.S|re.I)
            self.assertNotRegex(visible,OLD)
        self.assertTrue((ROOT/"config/nexus.ico").is_file())

    def test_launchers_and_prompt(self):
        for f in [*ROOT.glob("NEXUS*.bat"),ROOT/"NEXUS.cmd",ROOT/"core/prompt.txt",
                  ROOT/"tools/launcher/nexus_launcher.ps1",*ROOT.glob("agents/*.md")]:
            self.assertNotRegex(f.read_text("utf8"), OLD)

    def test_status(self):
        for state in ("Idle","Thinking","Listening","Speaking","Executing"):
            self.assertEqual(branding.hud_label(True,state),"NEXUS • ONLINE")
            self.assertEqual(branding.hud_label(False,state),"NEXUS • OFFLINE")
        self.assertEqual(branding.hud_label(True,"Error"),"NEXUS • ERROR")
