"""The smolrunner-helper command: a token that stays, and a helper that answers on its own port."""
import os
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HELPER = Path(__file__).resolve().parent.parent / "helper"
sys.path.insert(0, str(HELPER))
from smolhelper import cli, sandbox  # noqa: E402

RUN = f"import sys; sys.path.insert(0, {str(HELPER)!r}); from smolhelper.cli import main; sys.exit(main())"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Token(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "token")

    def test_stays_the_same(self):
        first = cli.load_token(self.path)
        self.assertGreaterEqual(len(first), 20)
        self.assertEqual(cli.load_token(self.path), first)

    def test_owner_only(self):
        cli.load_token(self.path)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        cli.load_token(self.path, renew=True)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path], "no half-written copy left")

    def test_renew(self):
        first = cli.load_token(self.path)
        self.assertNotEqual(cli.load_token(self.path, renew=True), first)

    def test_broken_file_is_replaced(self):
        self.path.write_text("short\n")
        self.assertGreaterEqual(len(cli.load_token(self.path)), 20)


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name, "data")

    def run_main(self, *args):
        return subprocess.run([sys.executable, "-I", "-c", RUN, "--data", str(self.data), *args],
                              capture_output=True, text=True, timeout=30)

    def test_show_token(self):
        first = self.run_main("--show-token")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.run_main("--show-token").stdout, first.stdout, "same token again")
        self.assertNotEqual(self.run_main("--show-token", "--new-token").stdout, first.stdout)
        self.assertEqual(stat.S_IMODE(self.data.stat().st_mode), 0o700)

    def test_serves_on_its_port_until_stopped(self):
        port = free_port()
        token = self.run_main("--show-token").stdout.strip()
        process = subprocess.Popen([sys.executable, "-I", "-c", RUN, "--data", str(self.data), "--no-sandbox",
                                    "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertTrue(process.stdout.readline().startswith(f"Ready! The helper listens on 127.0.0.1:{port}"))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = f"http://127.0.0.1:{port}/page?url=https://example.org"
        with self.assertRaises(urllib.error.HTTPError) as e:
            opener.open(url)
        self.assertEqual(e.exception.code, 403)
        e.exception.close()
        with opener.open(urllib.request.Request(url, headers={"X-Smolrunner-Token": token})) as r:
            self.assertIn(b"external", r.read())
        process.send_signal(signal.SIGINT)
        self.assertEqual(process.wait(10), 0)
        process.stdout.close()
        process.stderr.close()

    def test_port_in_use(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            result = self.run_main("--no-sandbox", "--port", str(busy.getsockname()[1]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already in use", str(result.stderr))


class Message(unittest.TestCase):
    def test_token_only_in_a_terminal(self):
        shown = cli.ready_message(7071, "SECRET-TOKEN", True)
        self.assertIn("SECRET-TOKEN", shown)
        self.assertNotIn("--show-token", shown)
        hidden = cli.ready_message(7071, "SECRET-TOKEN", False)
        self.assertNotIn("SECRET-TOKEN", hidden)
        self.assertIn("smolrunner-helper --show-token", hidden)

    def test_other_port_is_mentioned(self):
        self.assertNotIn("smolrunner_helper_url", cli.ready_message(7071, "t", False))
        self.assertIn("http://127.0.0.1:9000", cli.ready_message(9000, "t", False))

    def test_a_pipe_gets_no_token(self):
        """Run as a service, the output goes to the log."""
        port = free_port()
        data = tempfile.mkdtemp()
        token = subprocess.run([sys.executable, "-I", "-c", RUN, "--data", data, "--show-token"],
                               capture_output=True, text=True).stdout.strip()
        process = subprocess.Popen([sys.executable, "-I", "-c", RUN, "--data", data, "--no-sandbox", "--port", str(port)],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        lines = [process.stdout.readline() for _ in range(8)]
        self.assertIn("Ready!", lines[0])
        self.assertNotIn(token, "".join(lines))
        process.send_signal(signal.SIGINT)
        process.wait(10)
        process.stdout.close()


class Sandbox(unittest.TestCase):
    """Only the command line; test_sandbox.py runs it for real."""

    def test_code_cannot_be_changed_and_port_is_passed(self):
        command = sandbox.sandbox_command(Path("/state"), Path("/code/smolhelper"), 7071)
        at = command.index("--dir")
        self.assertEqual(command[at - 2:at + 2], ["--perms", "0555", "--dir", "/helper"])
        self.assertEqual(command[at + 2:at + 5], ["--ro-bind", "/code/smolhelper", "/helper/smolhelper"])
        self.assertEqual(command[-2:], ["--port", "7071"])
        self.assertNotIn("--port", sandbox.sandbox_command(Path("/state")))


if __name__ == "__main__":
    unittest.main()
