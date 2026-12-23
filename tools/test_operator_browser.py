"""Playwright with an ephemeral profile and intercepted pages. No outside network."""
import unittest
from unittest.mock import AsyncMock
from pathlib import Path
from actions.browser_control import _BrowserSession
from core import outcome


class BrowserFixture(unittest.IsolatedAsyncioTestCase):
    async def test_navigation_forms_and_errors(self):
        from playwright.async_api import async_playwright
        async with async_playwright() as pw:
            exe = next((p for p in (pw.chromium.executable_path,
                       r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                       r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
                       if Path(p).is_file()), None)
            if not exe:
                self.skipTest("Install a Chromium-based browser")
            browser = await pw.chromium.launch(executable_path=exe, headless=True)
            try:
                context = await browser.new_context()
                page = await context.new_page()
                async def fixture(route):
                    if route.request.url.endswith("redirect"):
                        return await route.fulfill(content_type="text/html", body=(
                            '<script>history.replaceState({}, "", "/wrong?token=private")</script>'
                            '<input type="password">'))
                    await route.fulfill(status=404 if route.request.url.endswith("missing") else 200,
                        content_type="text/html", body='<h1>Local fixture</h1><input id="name"><input type="password" id="secret">')
                await page.route("**/*", fixture)
                sess = object.__new__(_BrowserSession)
                sess._get_page = AsyncMock(return_value=page)
                sess.profile_kind = "temporary"
                reply = await sess.go_to("https://fixture.example/document")
                self.assertTrue(outcome.verified(reply), reply)
                self.assertIn("Local fixture", await sess.get_text())
                self.assertTrue(outcome.verified(await sess.fill_form({"#name":"Sample"})))
                self.assertFalse(outcome.verified(await sess.fill_form({"#name":"Changed", "#secret":"No"})))
                self.assertEqual(await page.locator("#name").input_value(), "Sample")
                self.assertEqual(await page.locator("#secret").input_value(), "")
                sess.profile_kind = "separate"
                sess._context = page.context
                await page.context.route("**/*", fixture)
                reply = await sess.open_portal("https://fixture.example/login")
                self.assertTrue(outcome.verified(reply), reply)
                self.assertEqual(await sess._page.locator("#secret").input_value(), "")
                self.assertEqual(await page.locator("#name").input_value(), "Sample")
                reply = await sess.open_portal("https://fixture.example/redirect")
                self.assertIn("status=unverified", reply)
                self.assertNotIn("private", reply)
                self.assertIn("HTTP 404", await sess.open_portal("https://fixture.example/missing"))
                with self.assertRaisesRegex(RuntimeError, "HTTP 404"):
                    await sess.go_to("https://fixture.example/missing")
            finally:
                await browser.close()
