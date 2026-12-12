import io
import json
import os
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "helper"))
from smolhelper import images, parse, urls  # noqa: E402
from smolhelper.fetch import Fetcher  # noqa: E402
from smolhelper.server import HelperServer  # noqa: E402

GIF = bytes.fromhex("47494638396102000100800000ff00000000ff2c000000000200010000020244 0a003b".replace(" ", ""))


def serve(answer, context=None):
    """Run a one-line-request server; returns (server, port)."""
    class H(socketserver.StreamRequestHandler):
        def setup(self):
            if context:
                self.request = context.wrap_socket(self.request, server_side=True)
            super().setup()

        def handle(self):
            self.wfile.write(answer(self.rfile.readline()))

    class S(socketserver.ThreadingTCPServer):
        daemon_threads = True

        def handle_error(self, *a):
            pass
    s = S(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, s.server_address[1]


class Urls(unittest.TestCase):
    def test_round_trip(self):
        for u in ("gopher://h/", "gopher://h:7070/0/a%20b?c", "gopher://h/7/s%09hi%20there", "gopher://h/1/%FF"):
            self.assertEqual(str(urls.parse_gopher(u)), u.replace("?", "%3F"))

    def test_bare_host(self):
        self.assertEqual(urls.normalize("sdf.org"), "gopher://sdf.org")

    def test_rejects_injection(self):
        with self.assertRaises(urls.BadURL):
            urls.parse_gopher("gopher://h/0a%0D%0AEVIL")
        with self.assertRaises(urls.BadURL):
            urls.normalize("gemini://h/\r\nx")

    def test_parent(self):
        self.assertEqual(urls.parent("gopher://h/0/a/b.txt"), "gopher://h/1/a/")
        self.assertEqual(urls.parent("gopher://h/1/a"), "gopher://h/")
        self.assertIsNone(urls.parent("gopher://h/"))
        self.assertEqual(urls.parent("gemini://h/a/b/"), "gemini://h/a/")
        self.assertIsNone(urls.parent("gemini://h/"))


class Parsing(unittest.TestCase):
    def test_menu(self):
        menu = (b"iHello\tfake\t(NULL)\t0\r\n1Dir\t/d\texample.org\t70\r\n0R\xe9sum\xe9\t/r\texample.org\t7070\r\n"
                b"hWeb\tURL:https://x.org/\texample.org\t70\r\nhCaps\tURL:gemini://x.org/\texample.org\t70\r\n"
                b"broken line\r\n.\r\n1Never\t\tx\t70\r\n")
        lines = parse.gopher_menu(menu)
        self.assertEqual([l["t"] for l in lines], ["pre", "link", "link", "link", "link", "pre"])
        self.assertEqual(lines[1]["url"], "gopher://example.org/1/d")
        self.assertEqual((lines[2]["s"], lines[2]["url"]), ("Résumé", "gopher://example.org:7070/0/r"))
        self.assertEqual((lines[3]["url"], lines[3]["icon"]), ("https://x.org/", "web"))
        self.assertEqual(lines[4]["icon"], "capsule")

    def test_gemtext(self):
        text = "# T\n=> ../x.gmi Up\n=>b.png\n```\n  => pre\n```\n* item\n> q\n### deep\n"
        lines = parse.gemtext(text, "gemini://h/a/b")
        self.assertEqual([l["t"] for l in lines],
                         ["h1", "link", "link", "pre", "list", "quote", "h3", "text"])
        self.assertEqual(lines[1]["url"], "gemini://h/x.gmi")
        self.assertEqual((lines[2]["url"], lines[2]["icon"]), ("gemini://h/a/b.png", "image"))
        self.assertEqual(lines[3]["s"], "  => pre")

    def test_clean(self):
        self.assertEqual(parse.clean("\x1b[1;31mred\x1b[0m\x07 a\tb"), "red a   b")

    def test_html(self):
        lines = parse.html("<style>x</style><h1>Hi</h1><p>a <b>bold</b> word</p>")
        self.assertEqual([l["s"] for l in lines if l["s"]], ["Hi", "a bold word"])


class Images(unittest.TestCase):
    def test_gif(self):
        self.assertEqual(images.decode_gif(GIF), (2, 1, b"\xff\0\0\xff\0\0\xff\xff"))
        self.assertEqual(images.prepare(GIF)[1:], ("png", 2, 1))

    def test_gif_against_pillow(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        src = Image.effect_mandelbrot((211, 97), (-2, -1.5, 1, 1.5), 60).convert("P")
        for interlace in (0, 1):
            buf = io.BytesIO()
            src.save(buf, "GIF", interlace=interlace)
            png = images.prepare(buf.getvalue())[0]
            got = Image.open(io.BytesIO(png)).convert("RGB")
            self.assertEqual(got.tobytes(), src.convert("RGB").tobytes())

    def test_garbage(self):
        for junk in (b"", b"GIF89a", GIF[:20], b"\xff\xd8\xff", b"hello"):
            with self.assertRaises(images.ImageError):
                images.prepare(junk)


class Gopher(unittest.TestCase):
    def setUp(self):
        self.seen = []

        def answer(line):
            self.seen.append(line)
            return b"iinfo\t\t\t\r\n0doc\t/doc\tlocalhost\t70\r\n.\r\n" if b"doc" not in line else b"line 1\r\n.\r\n"
        self.server, self.port = serve(answer)
        self.f = Fetcher()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_menu_and_text(self):
        page, _ = self.f.fetch(f"127.0.0.1:{self.port}")
        self.assertEqual((page["kind"], page["format"], len(page["lines"])), ("page", "menu", 2))
        page, _ = self.f.fetch(f"gopher://127.0.0.1:{self.port}/0/doc")
        self.assertEqual(page["lines"], [{"t": "pre", "s": "line 1"}])

    def test_search(self):
        url = f"gopher://127.0.0.1:{self.port}/7/find"
        self.assertEqual(self.f.fetch(url)[0]["kind"], "input")
        page, _ = self.f.fetch(url, "two\twords\r\n")
        self.assertEqual(self.seen, [b"/find\ttwowords\r\n"])
        self.assertEqual(page["title"], "Search: twowords")
        self.assertTrue(page["search"])
        self.assertFalse(self.f.fetch(f"gopher://127.0.0.1:{self.port}/1/")[0]["search"])

    def test_private_blocked(self):
        page, _ = Fetcher(allow_private=False).fetch(f"gopher://127.0.0.1:{self.port}/")
        self.assertEqual((page["kind"], self.seen), ("error", []))
        self.assertIn("blocked", page["message"])

    def test_http_api(self):
        srv = HelperServer(("127.0.0.1", 0), self.f, "secret")
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/page?url=127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with self.assertRaises(urllib.error.HTTPError) as e:
            opener.open(url)
        e.exception.close()
        with opener.open(urllib.request.Request(url, headers={"X-Smolrunner-Token": "secret"})) as r:
            self.assertEqual(json.load(r)["kind"], "page")
        srv.shutdown()
        srv.server_close()


class Nex(unittest.TestCase):
    def test_nex(self):
        seen = []

        def answer(line):
            seen.append(line)
            return b"Hi\n=> about.txt About me\n=> ../\n=> nex://other.net\n=>no\n" if line.endswith(b"/\r\n") else b"text\n"
        server, port = serve(answer)
        base = f"nex://127.0.0.1:{port}/"
        page, _ = Fetcher().fetch(base + "a/b/")
        links = [(l["s"], l["url"], l["icon"]) for l in page["lines"] if l["t"] == "link"]
        self.assertEqual(links, [("About me", base + "a/b/about.txt", "text"), ("../", base + "a/", "menu"),
                                 ("nex://other.net", "nex://other.net", "menu")])
        self.assertEqual(page["up"], base + "a/")
        self.assertEqual(Fetcher().fetch(base + "a/b/about.txt")[0]["lines"], [{"t": "pre", "s": "text"}])
        self.assertEqual(seen, [b"a/b/\r\n", b"a/b/about.txt\r\n"])
        self.assertEqual(Fetcher().fetch(base + "a%0D%0Ab")[0]["kind"], "error")
        server.shutdown()
        server.server_close()


class Gemini(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.trust = os.path.join(self.dir.name, "trust.json")
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()
        self.dir.cleanup()

    def capsule(self):
        pem = os.path.join(self.dir.name, "c.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
                        "-keyout", pem, "-out", pem + ".crt"], check=True, capture_output=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(pem + ".crt", pem)

        def answer(line):
            path = line.decode().strip().partition("://")[2].partition("/")[2]
            return {"": b"20 text/gemini\r\n# Home\n=> page Next\n", "old": b"31 /\r\n", "loop": b"30 /loop\r\n",
                    "find?x": b"20 text/gemini\r\n# Found\n=> a A\n", "ask": b"10 Your name?\r\n", "ask?J%C3%B6": b"20 text/plain\r\nhi",
                    "img": b"20 image/gif\r\n" + GIF, "away": b"31 gopher://x/\r\n"}.get(path, b"51 Nope\r\n")
        s, port = serve(answer, ctx)
        self.servers.append(s)
        return f"gemini://127.0.0.1:{port}/"

    def test_pages(self):
        base, f = self.capsule(), Fetcher(self.trust)
        page, _ = f.fetch(base + "old")
        self.assertEqual((page["title"], page["url"]), ("Home", base))
        self.assertEqual(page["lines"][1]["url"], base + "page")
        self.assertFalse(page["search"])
        self.assertTrue(f.fetch(base + "find?x")[0]["search"])
        self.assertIn("too many", f.fetch(base + "loop")[0]["message"])
        self.assertIn("Nope", f.fetch(base + "gone")[0]["message"])
        self.assertEqual(f.fetch(base + "ask")[0]["prompt"], "Your name?")
        self.assertEqual(f.fetch(base + "ask", "Jö")[0]["lines"][0]["s"], "hi")
        self.assertEqual(f.fetch(base + "away")[0]["lines"][1]["url"], "gopher://x/")
        page, blob = f.fetch(base + "img")
        self.assertEqual((page["kind"], blob[:4]), ("image", b"\x89PNG"))

    def test_changed_certificate(self):
        base = self.capsule()
        key = base[len("gemini://"):-1]
        Path(self.trust).write_text(json.dumps({key: "0" * 64}))
        page, _ = Fetcher(self.trust).fetch(base)
        self.assertEqual((page["kind"], page["code"]), ("error", "cert"))
        self.assertEqual(Fetcher(self.trust).fetch(base, accept="f" * 64)[0]["kind"], "error")
        self.assertEqual(Fetcher(self.trust).fetch(base, accept=page["fingerprint"])[0]["kind"], "page")
        self.assertEqual(Fetcher(self.trust).fetch(base)[0]["kind"], "page")


if __name__ == "__main__":
    unittest.main()
