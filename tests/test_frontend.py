from pathlib import Path
import shutil
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_TEST_SCRIPT = REPO_ROOT / "tests" / "test_frontend_player.js"
PUBLIC_SCRIPT = REPO_ROOT / "public" / "script.js"
MACOS_JSC = Path(
    "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
)


def find_js_runtime():
    node_bin = shutil.which("node")
    if node_bin:
        return [node_bin, str(FRONTEND_TEST_SCRIPT)]
    for candidate in (Path("/opt/homebrew/bin/node"), Path("/usr/local/bin/node")):
        if candidate.is_file():
            return [str(candidate), str(FRONTEND_TEST_SCRIPT)]
    if MACOS_JSC.is_file():
        return [str(MACOS_JSC), str(FRONTEND_TEST_SCRIPT), "--", str(PUBLIC_SCRIPT)]
    return None


class TestFrontendPlayerSuite(unittest.TestCase):
    def test_frontend_dual_deck_media_session_and_security_suite(self):
        cmd = find_js_runtime()
        if cmd is None:
            self.fail("No JavaScript runtime (node or macOS jsc) found to run frontend tests")

        proc = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Frontend JS test suite failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("FRONTEND PLAYER TEST SUITE PASSED", proc.stdout)


if __name__ == "__main__":
    unittest.main()
