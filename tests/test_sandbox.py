"""Checks what the sandboxed helper can reach. Needs a system where bwrap works."""
import runpy
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
launcher = runpy.run_path(str(ROOT / "smolrunner"))

PROBE = """
import os, socket, sys
def can(f):
    try: f(); return True
    except OSError: return False
state = sys.argv[1]
print(dict(
    home=os.path.exists(sys.argv[2]), run=os.path.exists('/run'), var=os.path.exists('/var'),
    processes=len([p for p in os.listdir('/proc') if p.isdigit()]) > 3,
    write_code=can(lambda: open('/helper/x', 'w')), write_usr=can(lambda: open('/usr/x', 'w')),
    write_state=can(lambda: open('/state/x', 'w')), env=sorted(os.environ),
))
"""


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_isolation(self):
        command = launcher["sandbox_command"](self.state)
        command = command[:command.index("-I")] + ["-I", "-c", PROBE, "/state", str(Path.home())]
        out = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        seen = eval(out.stdout)
        self.assertTrue(seen.pop("write_state"))
        self.assertLessEqual(set(seen.pop("env")), {"LANG", "PATH", "PWD", "LC_CTYPE"})
        self.assertEqual({k for k, v in seen.items() if v}, set())

    def test_certificates(self):
        """Without the system's certificates, no HTTPS page would open."""
        probe = ("import glob, ssl\n"
                 "paths = ssl.get_default_verify_paths()\n"
                 "files = [paths.cafile] if paths.cafile else glob.glob(paths.capath + '/*')[:20]\n"
                 "print(files and all('BEGIN' in open(f, errors='replace').read() for f in files))")
        command = launcher["sandbox_command"](self.state)
        out = subprocess.run(command[:command.index("-I")] + ["-I", "-c", probe], capture_output=True, text=True)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, "True"), out.stderr)

    def test_helper_answers_and_quits(self):
        process, port = launcher["start_helper"](self.state, "secret", False, True)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = f"http://127.0.0.1:{port}/page?url=https://example.org"
        with self.assertRaises(urllib.error.HTTPError) as e:
            opener.open(url)
        e.exception.close()
        with opener.open(urllib.request.Request(url, headers={"X-Smolrunner-Token": "secret"})) as r:
            self.assertIn(b"external", r.read())
        process.stdin.close()
        self.assertEqual(process.wait(5), 0)
        process.stdout.close()


if __name__ == "__main__":
    unittest.main()
