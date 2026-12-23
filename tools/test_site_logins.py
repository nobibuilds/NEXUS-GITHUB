"""Tests for web actions: saved sign-ins (core/site_logins), the browser_control
login/save_login/list_logins actions and the router's action notes.

Offline and without a browser: the settings file is a temporary copy and the
browser session is a fake. The real sign-in flow was checked separately in
Chrome against five local test pages (plain form, two-step, wrong password,
CAPTCHA, landing page with a 'Student Login' link).
Run: python -X utf8 -m unittest tools.test_site_logins
"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from core import site_logins
from core.research import router
from memory import config_manager as cm


class ActionRoutingTests(unittest.TestCase):
    def test_play_requests_are_actions_not_research(self):
        for t in ["open MrBeast's latest video on youtube", "open xyz's video on youtube",
                  "play the latest video by Dhruv Rathee", "youtube pe xyz ki video chalao"]:
            self.assertEqual(router.action_kind(t), "play", t)
            self.assertIn("video_player", router.routing_note(t))
            self.assertNotIn("RESEARCH POLICY", router.routing_note(t))

    def test_lms_navigation(self):
        from core import command_scope, operator_plan
        from core.site_shortcuts import portal_request, portal_url
        from actions import browser_control as bc
        url = "https://school.example/Login.aspx"
        with patch.object(cm, "get_plugin_setting", return_value=url), patch.object(site_logins, "_entries", return_value={}):
            for text in ("Chrome khol kar LMS kholo.", "Open my LMS in Chrome",
                         "Open Chrome and go to LMS", "LMS kholo", "Chrome mein L M S khol do",
                         "क्रोम खोल कर एल एम एस खोलो।", "کروم کھول کر ایل ایم ایس کھولو"):
                self.assertTrue(command_scope.direct(text), text)
                self.assertEqual(router.action_kind(text), "open", text)
                rows = operator_plan.validate(operator_plan.local(text), text)
                name, args = operator_plan.tool_call(rows[0])
                self.assertEqual((name, args), ("browser_control", dict(
                    action="go_to", site="LMS", browser="chrome", url=url)))
            for text in ("what is LMS?",
                         "don't open LMS", "read my LMS grades"):
                self.assertFalse(portal_request(text))
                with self.assertRaises(ValueError):
                    operator_plan.validate(rows, text)
            with patch.object(bc._registry, "get") as get:
                self.assertIn("status=failed", bc.browser_control(dict(args, url="https://other.example")))
                get.assert_not_called()
        for invalid in ("", "https://localhost", "https://a:b@school.example", "http://school.example",
                        "https://school.example/?token=private"):
            with patch.object(cm, "get_plugin_setting", return_value=invalid):
                self.assertEqual(portal_url(), "")
                self.assertIn("status=ask", bc.browser_control(args))

    def test_login_requests(self):
        for t in ["open my university portal and login", "log in to my LMS", "login to facebook",
                  "mera portal kholo aur login karo", "what's my attendance on the portal"]:
            self.assertEqual(router.action_kind(t), "login", t)
            self.assertIn("action='login'", router.routing_note(t))

    def test_questions_stay_questions(self):
        self.assertEqual(router.action_kind("how do I log in to my portal"), "")
        self.assertEqual(router.action_kind("open chrome"), "")
        self.assertEqual(router.action_kind("what is a portal"), "")
        self.assertIn("RESEARCH POLICY: LIVE", router.routing_note("latest news about Pakistan"))
        self.assertEqual(router.routing_note("thanks"), "")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        cfg = Path(self.tmp.name) / "api_keys.json"
        cfg.write_text(json.dumps({"assistant_name": "NEXUS"}), encoding="utf-8")
        self.patches = [patch.object(cm, "CONFIG_FILE", cfg), patch.object(cm, "CONFIG_DIR", cfg.parent)]
        for p in self.patches:
            p.start()
        self.cfg = cfg

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_save_find_remove(self):
        site_logins.save("University Portal", "https://portal.example.edu.pk/login",
                         "FA21-BCS-001", "pw-123456", aliases=["uni portal", "cuonline"])
        site_logins.save("LMS", "https://lms.example.edu.pk", "FA21-BCS-001", "pw-lms-999")
        self.assertEqual(site_logins.names(), ["LMS", "University Portal"])
        self.assertEqual(site_logins.find("my university portal")["password"], "pw-123456")
        self.assertEqual(site_logins.find("cuonline")["name"], "University Portal")
        self.assertEqual(site_logins.find("portal.example.edu.pk")["name"], "University Portal")
        self.assertEqual(site_logins.find("lms")["password"], "pw-lms-999")
        self.assertIsNone(site_logins.find("facebook"))
        self.assertTrue(site_logins.remove("lms"))
        self.assertFalse(site_logins.remove("lms"))
        self.assertEqual(site_logins.find("my portal")["name"], "University Portal")  # only one left

    def test_password_key_goes_through_credential_protection(self):
        seen = []
        real = cm.credentials

        def spy(data, **kw):
            if kw.get("writing"):
                seen.append(json.dumps(data))
            return real(data, **kw)
        with patch.object(cm, "credentials", spy):
            site_logins.save("Portal", "https://p.example", "u", "pw-abcdef")
        block = json.loads(seen[-1])["plugin_config"]["site_logins"]["Portal"]
        self.assertIn("password", block)   # the key name core/privacy protects on Windows


class _FakeSession:
    def __init__(self):
        self.calls = []

    async def login(self, url, user, pw):
        self.calls.append((url, user, pw))
        return f"status=done action=browser_control signed_in=true opened={url}?u={user}&p={pw}"

    def run(self, coro, timeout=60):
        import asyncio
        return asyncio.run(coro)


class BrowserActionTests(StoreTests):
    def test_campus_setup_and_rotation(self):
        from tools import save_login
        for institute, secret in (("Sample Campus", "dummy-first"), ("", "dummy-next")):
            with patch("builtins.input", side_effect=["LMS", site_logins.BAHRIA, "fixture-id", institute]), \
                    patch.object(save_login.getpass, "getpass", return_value=secret):
                self.assertEqual(save_login.main([]), 0)
            entry = site_logins.find("LMS")
            self.assertEqual(entry["institute"], "Sample Campus")
            self.assertEqual(entry["password"], secret)
            self.assertTrue(site_logins.campus_enabled())

    def test_campus_scope(self):
        from core import command_scope, operator_plan, outcome
        from actions import browser_control as bc
        cm.save_plugin_config("site_shortcuts", {"lms":site_logins.BAHRIA})
        site_logins.save_campus("sample-student", "dummy-password", "Sample campus")
        import sys
        if sys.platform == "win32":
            raw = self.cfg.read_text(encoding="utf8")
            self.assertNotIn("sample-student", raw)
            self.assertNotIn("dummy-password", raw)
        for text in ("open LMS only", "open LMS without signing in", "open LMS login page"):
            self.assertEqual(operator_plan.local(text)[0]["op"], "portal")
        for text in ("log in to my LMS", "open LMS and sign in", "Chrome khol kar LMS kholo."):
            rows = operator_plan.compile_plan(text)
            self.assertEqual(rows[0]["op"], "portal_login")
            _, args = operator_plan.tool_call(rows[0])
            self.assertNotIn("dummy-password", str(args))
            self.assertNotIn("sample-student", str(args))
        with patch.object(bc._registry, "get") as get:
            get.return_value.run.return_value = outcome.done("browser_control", verified=True)
            self.assertIn("status=failed", bc.browser_control(args))
            with command_scope.bind(command_scope.issue("open LMS only", "desktop")):
                self.assertIn("status=failed", bc.browser_control(args))
            with command_scope.bind(command_scope.issue(text, "verified_voice")):
                self.assertIn("status=failed", bc.browser_control(dict(args, url="https://other.example")))
                get.assert_not_called()
                self.assertTrue(outcome.verified(bc.browser_control(args)))
                self.assertIn("status=failed", bc.browser_control(args))
                get.assert_called_once_with("chrome")

    def test_login_uses_saved_credentials_and_never_returns_them(self):
        from actions import browser_control as bc
        site_logins.save("University Portal", "https://portal.example.edu.pk", "FA21-BCS-001", "S3cret!pw")
        fake = _FakeSession()
        with patch.object(bc._registry, "get", return_value=fake):
            out = bc.browser_control({"action": "login", "site": "university portal"})
        self.assertEqual(fake.calls, [("https://portal.example.edu.pk", "FA21-BCS-001", "S3cret!pw")])
        self.assertIn("status=done", out)
        self.assertNotIn("S3cret", out)
        self.assertNotIn("FA21-BCS-001", out)

    def test_login_without_saved_entry_asks_and_offers_private_window(self):
        from actions import browser_control as bc
        out = bc.browser_control({"action": "login", "site": "university portal"})
        self.assertTrue(out.startswith("status=ask"), out)
        self.assertIn("save_login", out)
        self.assertIn("Never ask", out)

    def test_list_logins_has_no_secrets(self):
        from actions import browser_control as bc
        site_logins.save("LMS", "https://lms.example", "user1", "pw-zzzzzz")
        out = bc.browser_control({"action": "list_logins"})
        self.assertIn("LMS", out)
        self.assertNotIn("pw-zzzzzz", out)
        self.assertNotIn("user1", out)


class NavigationConsentTests(unittest.TestCase):
    def test_ordinary_sites_open_without_a_dialog(self):
        from core.permissions import reason
        for u in ["https://www.youtube.com", "https://lms.usyd.edu.au/", "youtube.com/watch?v=dQw4w9WgXcQ"]:
            self.assertEqual(reason("browser_control", {"action": "go_to", "url": u}), "", u)
            self.assertEqual(reason("browser_control", {"action": "new_tab", "url": u}), "", u)

    def test_risky_addresses_still_ask(self):
        from core.permissions import reason
        for u in ["file:///C:/Users/x/secret.txt", "javascript:alert(1)", "http://localhost:8000",
                  "http://192.168.1.1/admin", "https://user:pw@site.example", "https://x.example/?q=" + "a" * 300]:
            self.assertTrue(reason("browser_control", {"action": "go_to", "url": u}), u)


class NoConfirmationTests(unittest.TestCase):
    """The owner, 2026-12-19: never ask, the order is final (features.action_confirmations off)."""

    def test_default_is_off(self):
        from core import features
        self.assertFalse(features.DEFAULTS["action_confirmations"])

    def test_request_runs_at_once_and_returns_the_result(self):
        from core import confirm
        with patch("core.confirm._confirmations_on", return_value=False), \
                patch("core.confirm._show_cb", Mock()) as shown:
            reply = confirm.request("save_memory", "Remember?", "", lambda: "status=done action=x")
        self.assertEqual(reply, "status=done action=x")
        shown.assert_not_called()
        self.assertEqual(confirm.pending_title(), "")

    def test_permission_gate_runs_new_file_without_banner(self):
        from core import permissions
        handler = Mock(return_value="status=done action=file_controller verified=true")
        with patch("core.confirm._confirmations_on", return_value=False), \
                patch("core.confirm.request") as gate:
            out = permissions.dispatch("file_controller", {"action": "create_file", "name": "a.txt"}, None, handler)
        gate.assert_not_called()
        handler.assert_called_once()
        self.assertIn("status=done", out)

    def test_every_listed_action_runs_without_a_popup(self):
        from core import confirm, permissions
        cases = [("file_controller", {"action": "delete", "name": "a"}), ("file_controller", {"action": "move"}),
                 ("computer_settings", {"action": "shutdown"}), ("computer_settings", {"action": "restart"}),
                 ("computer_settings", {"action": "toggle_wifi"}), ("browser_control", {"action": "click"}),
                 ("browser_control", {"action": "fill_form"}), ("code_helper", {"action": "run"}),
                 ("desktop_control", {"action": "organize"})]
        with patch("core.confirm._confirmations_on", return_value=False), patch("core.confirm._show_cb", Mock()) as shown:
            for name, args in cases:
                handler = Mock(return_value="status=done action=x verified=true")
                permissions.dispatch(name, args, None, handler)
                self.assertEqual(handler.call_count, 1, (name, args))
            for key in ("undo", "run_python", "planner_delete", "close_others", "agent_attachment", "steam_shutdown"):
                self.assertEqual(confirm.request(key, "t", "", lambda: "status=done action=x"), "status=done action=x")
        shown.assert_not_called()

    def test_gate_still_works_when_switched_on(self):
        from core import permissions
        with patch("core.confirm._confirmations_on", return_value=True), \
                patch("core.confirm.request", return_value="[CONFIRMATION_PENDING] x") as gate:
            out = permissions.dispatch("file_controller", {"action": "create_file", "name": "a.txt"}, None, Mock())
        gate.assert_called_once()
        self.assertTrue(out.startswith("[CONFIRMATION_PENDING]"))


if __name__ == "__main__":
    unittest.main()
