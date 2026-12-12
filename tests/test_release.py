"""The zip for ContentDB, made from the last commit."""
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAME = ROOT / "games/smolrunner"


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.zip = Path(tmp.name, "new/smolrunner.zip")

    def make(self):
        return subprocess.run([sys.executable, str(ROOT / "tools/make_release.py"), "--output", str(self.zip)],
                              capture_output=True, text=True)

    def test_contents(self):
        result = self.make()
        self.assertEqual(result.returncode, 0, result.stderr)
        with zipfile.ZipFile(self.zip) as zipped:
            names = set(zipped.namelist())
            self.assertLessEqual({"game.conf", "LICENSE", "README.md", ".cdb.json", "screenshot.png",
                                  "settingtypes.txt", "mods/smolrunner/init.lua"}, names)
            self.assertFalse([n for n in names if "helper" in n or n.endswith((".py", ".pyc"))])
            meta = json.loads(zipped.read(".cdb.json"))
            self.assertEqual((meta["type"], meta["name"], meta["licenses"], meta["ai_disclosure"]),
                             ("GAME", "smolrunner", ["MIT", "Apache-2.0"], "GENERATED"))
            self.assertIn("secure.http_mods", meta["long_description"])
            self.assertNotIn("repo", meta, "ContentDB does not take it from here")
            self.assertIn("min_minetest_version = 5.12", zipped.read("game.conf").decode())
        for name in ("LICENSE", "LICENSE-Apache-2.0.txt"):
            self.assertEqual((ROOT / name).read_text(), (GAME / name).read_text())

    def test_refuses_uncommitted_changes(self):
        stray = GAME / "stray-test-file"
        stray.write_text("x")
        self.addCleanup(stray.unlink)
        result = self.make()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stray-test-file", result.stderr)
        self.assertFalse(self.zip.exists())


if __name__ == "__main__":
    unittest.main()
