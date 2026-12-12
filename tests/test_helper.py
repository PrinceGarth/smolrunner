import gzip
import http.server
import io
import json
import os
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import zlib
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

    def test_html(self):
        """HTML is passed on as it is; the game has the parser."""
        server, port = serve(lambda line: b"<p>caf\xe9 <a href=x>y</a>")
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        page, _ = self.f.fetch(f"gopher://127.0.0.1:{port}/h/a/b.html")
        self.assertEqual((page["kind"], page["format"], page["title"]), ("page", "html", "b.html"))
        self.assertEqual(page["source"], "<p>caf\u00e9 <a href=x>y</a>")
        self.assertNotIn("lines", page)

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
        web = url.replace("/page?url=", "/web?url=http://")
        with self.assertRaises(urllib.error.HTTPError) as e:
            opener.open(web)
        e.exception.close()
        with opener.open(urllib.request.Request(web, headers={"X-Smolrunner-Token": "secret"})) as r:
            self.assertEqual(json.load(r)["kind"], "error", "that server does not speak HTTP")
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


class Web(unittest.TestCase):
    def serve(self, pages, context=None):
        """pages: path -> (status, headers, body). Returns the address without a final slash."""
        self.seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(handler):
                self.seen.append((handler.path, dict(handler.headers)))
                status, headers, body = pages.get(handler.path, (404, {}, b"no"))
                handler.send_response(status)
                for name, value in headers.items():
                    handler.send_header(name, value)
                handler.end_headers()
                handler.wfile.write(body)

        class S(http.server.ThreadingHTTPServer):
            def handle_error(self, *args):
                pass
        s = S(("127.0.0.1", 0), H)
        if context:
            s.socket = context.wrap_socket(s.socket, server_side=True)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f"{'https' if context else 'http'}://127.0.0.1:{s.server_address[1]}"

    def test_redirect(self):
        base = self.serve({"/old": (302, {"Location": "/new/#top"}, b""),
                           "/new/": (200, {"Content-Type": "text/html"}, b"<p>hi")})
        page, blob = Fetcher().web(base + "/old")
        self.assertEqual((page, blob), ({"url": base + "/new/", "type": "text/html", "text": "<p>hi"}, None))

    def test_redirect_loop(self):
        base = self.serve({"/": (301, {"Location": "/"}, b"")})
        page, _ = Fetcher().web(base)
        self.assertEqual(page["kind"], "error")
        self.assertIn("too many", page["message"])
        self.assertEqual(len(self.seen), 6)

    def test_redirect_to_another_protocol(self):
        base = self.serve({"/": (301, {"Location": "gemini://h/x"}, b"")})
        page, _ = Fetcher().web(base + "/")
        self.assertEqual((page["kind"], page["lines"][0]["url"], page["lines"][0]["icon"]), ("page", "gemini://h/x", "capsule"))

    def test_address(self):
        base = self.serve({"/a%20b%C3%A9?q=x%20y+z": (200, {"Content-Type": "text/plain"}, b"ok")})
        page, _ = Fetcher().web(base + "/a b\u00e9?q=x y+z#part")
        self.assertEqual((page.get("text"), page["url"]), ("ok", base + "/a%20b%C3%A9?q=x%20y+z"))
        self.assertEqual(Fetcher().web("http://127.0.0.1:x/")[0]["kind"], "error")
        self.assertEqual(Fetcher().web("http:///")[0]["kind"], "error")

    def test_encodings(self):
        html = {"Content-Type": "text/html"}
        base = self.serve({
            "/header": (200, {"Content-Type": 'text/html; Charset="koi8-r"'},
                        b"<meta charset=utf-8>" + "\u043c\u0438\u0440".encode("koi8-r")),
            "/meta": (200, html, b"<meta http-equiv=Content-Type content='text/html; charset=shift_jis'>"
                      + "\u732b".encode("shift_jis") + b"\xff"),
            "/none": (200, html, b"caf\xe9 \x93x\x94"),
            "/latin": (200, {"Content-Type": "text/html; charset=iso-8859-1"}, b"\x93x\x94"),
            "/utf8": (200, html, b"\xef\xbb\xbfcaf\xc3\xa9"),
            "/odd": (200, {"Content-Type": "text/html; charset=hex"}, b"caf\xc3\xa9")})
        texts = {path: Fetcher().web(base + path)[0].get("text", "")
                 for path in ("/header", "/meta", "/none", "/latin", "/utf8", "/odd")}
        self.assertTrue(texts["/header"].endswith("\u043c\u0438\u0440"))
        self.assertTrue(texts["/meta"].endswith("\u732b\ufffd"))
        self.assertEqual(texts["/none"], "caf\u00e9 \u201cx\u201d")
        self.assertEqual(texts["/latin"], "\u201cx\u201d")
        self.assertEqual((texts["/utf8"], texts["/odd"]), ("caf\u00e9", "caf\u00e9"))

    def test_types(self):
        def typed(name, body=b"x"):
            return 200, {"Content-Type": name} if name else {}, body
        base = self.serve({"/gif": typed("image/gif", GIF), "/zip": typed("application/zip", b"x" * (5 * 1024 * 1024)),
                           "/json": typed("application/json; charset=utf-8", b"{}"), "/xhtml": typed("application/xhtml+xml"),
                           "/svg": typed("image/svg+xml", b"<svg/>"), "/none": typed(None, b" <p>x"),
                           "/noneb": typed(None, b"a\0b")})
        f = Fetcher()
        page, blob = f.web(base + "/gif")
        self.assertEqual((page["kind"], page["ext"], blob[:4]), ("image", "png", b"\x89PNG"))
        self.assertEqual([f.web(base + p)[0].get("kind") for p in ("/zip", "/svg", "/noneb")], ["external"] * 3)
        self.assertEqual([f.web(base + p)[0].get("type") for p in ("/json", "/xhtml", "/none")],
                         ["text/plain", "text/html", "text/html"])
        page, _ = f.web(base + "/gone")
        self.assertEqual(page["kind"], "error")
        self.assertIn("404", page["message"])

    def test_limit(self):
        base = self.serve({"/": (200, {"Content-Type": "text/plain"}, b"x" * (4 * 1024 * 1024 + 1)),
                           "/fits": (200, {"Content-Type": "text/plain"}, b"x" * (4 * 1024 * 1024))})
        self.assertIn("larger than 4 MB", Fetcher().web(base + "/")[0]["message"])
        self.assertEqual(len(Fetcher().web(base + "/fits")[0]["text"]), 4 * 1024 * 1024)

    def test_compressed(self):
        def packed(name, body):
            return 200, {"Content-Type": "text/plain", "Content-Encoding": name}, body
        raw = zlib.compressobj(wbits=-15)
        base = self.serve({"/gzip": packed("gzip", gzip.compress(b"hello")), "/deflate": packed("deflate", zlib.compress(b"hello")),
                           "/raw": packed("deflate", raw.compress(b"hello") + raw.flush()),
                           "/bomb": packed("gzip", gzip.compress(b"x" * (5 * 1024 * 1024))),
                           "/broken": packed("gzip", b"hello"), "/br": packed("br", b"hello")})
        f = Fetcher()
        self.assertEqual([f.web(base + p)[0].get("text") for p in ("/gzip", "/deflate", "/raw")], ["hello"] * 3)
        self.assertIn("larger than 4 MB", f.web(base + "/bomb")[0]["message"])
        self.assertEqual([f.web(base + p)[0].get("kind") for p in ("/broken", "/br")], ["error"] * 2)
        self.assertEqual(self.seen[0][1]["Accept-Encoding"], "identity")

    def test_private_blocked(self):
        base = self.serve({"/": (302, {"Location": "/secret"}, b""), "/secret": (200, {}, b"x")})
        page, _ = Fetcher(allow_private=False).web(base + "/")
        self.assertEqual((page["kind"], self.seen), ("error", []))
        self.assertIn("blocked", page["message"])

        port = int(base.rpartition(":")[2])

        class OnlyFirstIsPublic(Fetcher):
            def connect(self, host, port_, deadline):
                if host == "public.test":
                    return socket.create_connection(("127.0.0.1", port))
                return super().connect(host, port_, deadline)
        base2 = self.serve({"/": (302, {"Location": base + "/secret"}, b"")})
        port = int(base2.rpartition(":")[2])
        page, _ = OnlyFirstIsPublic(allow_private=False).web("http://public.test/")
        self.assertIn("blocked", page["message"])
        self.assertEqual([path for path, _ in self.seen], ["/"])

    def test_slow_server(self):
        """The time limit is for the whole page, not for every piece of it."""
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def drip():
            sock, _ = server.accept()
            with sock:
                try:
                    sock.sendall(b"HTTP/1.0 200 OK\r\n")
                    while True:
                        sock.sendall(b"X: y\r\n")
                        time.sleep(0.2)
                except OSError:
                    pass
        threading.Thread(target=drip, daemon=True).start()
        start = time.monotonic()
        with unittest.mock.patch("smolhelper.web.TIMEOUT", 1):
            page, _ = Fetcher().web(f"http://127.0.0.1:{server.getsockname()[1]}/")
        self.assertIn("too long", page["message"])
        self.assertLess(time.monotonic() - start, 3)

    def test_certificate(self):
        with tempfile.TemporaryDirectory() as tmp:
            pem = os.path.join(tmp, "c.pem")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
                            "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", pem, "-out", pem + ".crt"],
                           check=True, capture_output=True)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(pem + ".crt", pem)
            base = self.serve({"/": (200, {"Content-Type": "text/plain"}, b"ok")}, context)
            f = Fetcher()
            page, _ = f.web(base + "/")
            self.assertEqual((page["kind"], self.seen), ("error", []))
            self.assertIn("certificate", page["message"])
            self.assertNotIn("code", page, "the game would offer to trust it")
            f.web_tls.load_verify_locations(pem + ".crt")
            self.assertEqual(f.web(base + "/")[0].get("text"), "ok")


if __name__ == "__main__":
    unittest.main()
