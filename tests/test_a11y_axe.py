from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import unittest

try:
    from axe_playwright_python.sync_playwright import Axe
    from playwright.sync_api import sync_playwright

    HAS_AXE_PLAYWRIGHT = True
except ImportError:
    HAS_AXE_PLAYWRIGHT = False

REPO_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = REPO_ROOT / "public"
AXE_OPTIONS = {
    "runOnly": {
        "type": "tag",
        "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
    }
}


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass


def _format_violations(label, violations):
    lines = [f"[{label}] {len(violations)} axe-core WCAG violation(s):"]
    for v in violations:
        nodes = v.get("nodes", [])
        targets = [", ".join(n.get("target", [])) for n in nodes[:3]]
        lines.append(
            f"  - ({v.get('impact', 'unknown')}) {v.get('id')}: {v.get('help')} "
            f"| nodes ({len(nodes)}): {'; '.join(targets)}"
        )
    return "\n".join(lines)


@unittest.skipUnless(
    HAS_AXE_PLAYWRIGHT,
    "Optional browser a11y suite: install playwright & axe-playwright-python in .venv to run.",
)
class TestAccessibilityAxe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(_QuietHandler, directory=str(PUBLIC_DIR))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}/"
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()

        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)
        cls.axe = Axe()

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None):
            cls.browser.close()
        if getattr(cls, "pw", None):
            cls.pw.stop()
        if getattr(cls, "server", None):
            cls.server.shutdown()
            cls.server.server_close()

    def _run_axe_audit(self, label, viewport, setup_fn=None):
        # bypass_csp=True is test-only so axe-core can inject into our strict CSP page
        context = self.browser.new_context(viewport=viewport, bypass_csp=True)
        page = context.new_page()
        try:
            page.goto(self.base_url, wait_until="networkidle")
            page.wait_for_selector(".station-card", timeout=10000)
            if setup_fn:
                setup_fn(page)
            results = self.axe.run(page, options=AXE_OPTIONS)
            violations = results.response.get("violations", [])
            self.assertEqual(
                violations,
                [],
                msg=_format_violations(label, violations),
            )
        finally:
            context.close()

    def test_desktop_dark_theme(self):
        self._run_axe_audit("desktop-dark", {"width": 1280, "height": 900})

    def test_desktop_light_theme(self):
        def switch_to_light(page):
            page.click("#theme-btn")
            page.click('input[name="theme-mode"][value="light"]')
            page.wait_for_function(
                "() => document.documentElement.dataset.theme === 'light'"
            )

        self._run_axe_audit("desktop-light", {"width": 1280, "height": 900}, switch_to_light)

    def test_desktop_theme_popover_and_recently_aired_open(self):
        def open_disclosures(page):
            page.click("#recently-aired-details summary")
            page.click("#theme-btn")
            page.wait_for_selector("#theme-menu:popover-open", timeout=5000)

        self._run_axe_audit(
            "desktop-popover-and-history",
            {"width": 1280, "height": 900},
            open_disclosures,
        )

    def test_desktop_about_drawer_open(self):
        def open_about(page):
            page.click("#about-btn")
            page.wait_for_selector("#about-drawer[open]", timeout=5000)

        self._run_axe_audit(
            "desktop-about-drawer",
            {"width": 1280, "height": 900},
            open_about,
        )

    def test_mobile_dark_theme(self):
        self._run_axe_audit("mobile-dark", {"width": 390, "height": 844})

    def test_mobile_light_theme(self):
        def switch_to_light(page):
            page.click("#theme-btn")
            page.click('input[name="theme-mode"][value="light"]')
            page.wait_for_function(
                "() => document.documentElement.dataset.theme === 'light'"
            )

        self._run_axe_audit("mobile-light", {"width": 390, "height": 844}, switch_to_light)


if __name__ == "__main__":
    unittest.main()
