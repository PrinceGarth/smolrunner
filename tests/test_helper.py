import gzip
import http.server
import io
import json
import os
import socket
import socketserver
import ssl
import struct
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
from smolhelper import images, parse, urls, web  # noqa: E402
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


class Icons(unittest.TestCase):
    def test_icons(self):
        for url, icon in (("https://h/", "web"), ("www.h.org", "web"), ("www.h.org:80", "web"), ("mailto:a@b.c", "mail"),
                          ("MAILTO:a@b.c", "mail"), ("telnet://h", "telnet"), ("spartan://h/", "other"), ("gemini://h/", "capsule")):
            self.assertEqual(parse.icon_for_url(url), icon, url)
        self.assertEqual(parse.gopher_menu(b"hMail\tURL:mailto:a@b.c\th\t70")[0]["icon"], "mail")


class Images(unittest.TestCase):
    def test_gif(self):
        self.assertEqual(images.decode_gif(GIF), (2, 1, b"\xff\0\0\xff\0\0\xff\xff"))
        self.assertEqual(images.prepare(GIF)[1:], ("png", 2, 1, {}))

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

    def animation(self, sizes=(90, 60), count=6, **options):
        """Returns the frames as Pillow sees them, and what the game gets."""
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow not installed")
        frames = []
        for i in range(count):
            frame = Image.new("RGBA", sizes)
            ImageDraw.Draw(frame).ellipse((i * 7, i * 5, i * 7 + 30, i * 5 + 20), (40 * (i % 6), 200, 90, 255))
            frames.append(frame)
        buf = io.BytesIO()
        frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], loop=0, **options)
        data, ext, w, h, animation = images.prepare(buf.getvalue())
        self.assertEqual((ext, w, h), ("png", *sizes))
        gif, want = Image.open(buf), []
        for i in range(gif.n_frames):
            gif.seek(i)
            want.append(gif.convert("RGBA"))
        strip = Image.open(io.BytesIO(data))
        height = strip.height // animation["frames"]
        got = [strip.crop((0, y, strip.width, y + height)) for y in range(0, strip.height, height)]
        return want, got, animation, buf.getvalue()

    def same_picture(self, a, b):
        from PIL import Image
        black = Image.new("RGBA", a.size, "black")
        self.assertEqual(Image.alpha_composite(black, a).tobytes(), Image.alpha_composite(black, b).tobytes())

    def test_animation(self):
        for disposal in (1, 2, 3):
            with self.subTest(disposal=disposal):
                want, got, animation, _ = self.animation(duration=80, disposal=disposal)
                self.assertEqual(animation, {"frames": 6, "frame_time": 80})
                for a, b in zip(want, got, strict=True):
                    self.same_picture(a, b)

    def test_animation_with_pauses(self):
        want, got, animation, _ = self.animation(count=3, duration=[100, 300, 100], disposal=2)
        self.assertEqual(animation, {"frames": 5, "frame_time": 100})
        for i, b in zip((0, 1, 1, 1, 2), got, strict=True):
            self.same_picture(want[i], b)

    def test_animation_without_times(self):
        """Like browsers, 0.1 seconds."""
        self.assertEqual(self.animation(duration=0)[2]["frame_time"], 100)

    def test_big_animation(self):
        start = time.monotonic()
        _, got, animation, _ = self.animation((800, 600), 60, duration=50, disposal=2)
        self.assertLess(time.monotonic() - start, 15)
        self.assertLessEqual(sum(f.height for f in got), images.MAX_STRIP_HEIGHT)
        self.assertAlmostEqual(animation["frames"] * animation["frame_time"], 3000, delta=100)
        self.assertGreater(got[0].height, 99)

    def test_hostile_animation(self):
        """Many frames that each make a lot of work."""
        head = b"GIF89a" + struct.pack("<HH", 3000, 3000) + b"\x80\0\0" + bytes(6)
        for control, w, h in ((b"\x0c", 1, 1), (b"\x08", 3000, 3000), (b"\x04", 1, 1)):
            frame = b"!\xf9\x04" + control + b"\0\0\0\0," + struct.pack("<HHHH", 0, 0, w, h) + b"\0\x02\x02D\x01\0"
            start = time.monotonic()
            images.prepare(head + frame * 100000 + b";")
            self.assertLess(time.monotonic() - start, 8)

    def test_broken_animation(self):
        """What arrived is shown."""
        want, _, _, data = self.animation(duration=80, disposal=2)
        for end in range(len(data) // 2, len(data), 7):
            images.prepare(data[:end])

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

    def test_addresses(self):
        """What the server must receive, after gopher://asciz.com/0/client-tests"""
        for address, sent in (
                ("/1/a/foo/%20%252525%23text", b"/a/foo/ %2525#text"),
                ("/1/a/foo%2F%20%252525%23text#fragment", b"/a/foo/ %2525#text"),
                ("/1/a/%3Fquery%20string%25%3F%23text", b"/a/?query string%?#text"),
                ("/1/a/?http://example.com/a/../b/./c//d", b"/a/?http://example.com/a/../b/./c//d"),
                ("/1/a/%09search%20string%25%2F%3F%23text", b"/a/\tsearch string%/?#text"),
                ("/#top", b""), ("/1#top", b"")):
            with self.subTest(address=address):
                self.seen.clear()
                self.f.fetch(f"gopher://127.0.0.1:{self.port}{address}")
                self.assertEqual(self.seen, [sent + b"\r\n"])

    def test_selectors(self):
        """A selector from a menu goes back to the server as it is."""
        for selector in (b"/a/foo/ %2525#text", b"/a/?query string%?#text", b"/?http://example.com/a/../b/./c/", b"no/slash",
                         b"URL:x", b"caf\xe9"):
            menu = parse.gopher_menu(b"1x\t" + selector + b"\t127.0.0.1\t%d\r\n" % self.port)
            self.seen.clear()
            self.f.fetch(menu[0]["url"])
            self.assertEqual(self.seen, [selector + b"\r\n"])
        self.seen.clear()
        self.f.fetch(f"gopher://127.0.0.1:{self.port}/7/find", "search string%/?#text")
        self.assertEqual(self.seen, [b"/find\tsearch string%/?#text\r\n"])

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
        self.servers, self.answers = [], {}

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
                    "img": b"20 image/gif\r\n" + GIF, "away": b"31 gopher://x/\r\n", **self.answers}.get(path, b"51 Nope\r\n")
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

    def test_strange_answers(self):
        """After the kinds of tests in the Gemini client torture test."""
        base, f = self.capsule(), Fetcher(self.trust)
        for answer, kind, part in (
                (b"20\r\nhi", "page", "hi"), (b"20 \r\nhi", "page", "hi"),
                (b"20 text/plain; charset=iso-8859-1\r\ncaf\xe9", "page", "caf\u00e9"),
                (b"20 text/plain; CHARSET=\"utf-8\"\r\ncaf\xc3\xa9", "page", "caf\u00e9"),
                (b"20 text/plain; charset=nonsense\r\nhi", "page", "hi"),
                (b"20 text/gemini; lang=en\r\nhi", "page", "hi"), (b"20 TEXT/Gemini\r\n# hi", "page", "hi"),
                (b"20 text/plain\r\n", "page", None), (b"20 application/x-y\r\n\0", "external", None),
                (b"", "error", "invalid"), (b"hello", "error", "invalid"), (b"2 text/gemini\r\nhi", "error", "invalid"),
                (b"200 text/gemini\r\nhi", "error", "invalid"), (b"xx a\r\n", "error", "invalid"),
                ("\u0662\u0660 text/plain\r\nhi".encode(), "error", "invalid"),
                (b"99 Odd\r\n", "error", "Odd"), (b"00 Odd\r\n", "error", "Odd"), (b"41\r\n", "error", "41"), (b"60 Who?\r\n", "error", "certificate"),
                (b"30 \r\n", "error", None), (b"30 http://[x/\r\n", "page", "another kind"), (b"30 gemini://\r\n", "error", None),
                (b"10 " + b"x" * 5000 + b"\r\n", "input", None), (b"44 5\r\n", "error", "44")):
            with self.subTest(answer=answer[:40]):
                self.answers["strange"] = answer
                page, _ = f.fetch(base + "strange")
                self.assertEqual(page["kind"], kind, page)
                self.assertNotIn("Internal", page.get("message", ""))
                if part:
                    self.assertIn(part, page.get("message") or page["lines"][0]["s"])

    def test_link_lines(self):
        lines = parse.gemtext("=> a A\n=>a A\n=>\ta\tA b\n=> \t a \t A \n=>a\n=>\n=>\u2003a A\n=> \u2003a\n=> a\u2003b c\n=> ../../x X\n"
                              "=> //other/x X\n=> ?q X\n#\n##\nEnd", "gemini://h/d/b")
        self.assertEqual([(l["t"], l["s"], l.get("url")) for l in lines], [
            ("link", "A", "gemini://h/d/a"), ("link", "A", "gemini://h/d/a"), ("link", "A b", "gemini://h/d/a"),
            ("link", "A", "gemini://h/d/a"), ("link", "gemini://h/d/a", "gemini://h/d/a"),
            # Only spaces and tabs separate, see gemini://rawtext.club/~nervuri/tests/spaces.gmi
            ("text", "=>\u2003a A", None), ("text", "=> \u2003a", None),
            ("link", "c", "gemini://h/d/a\u2003b"),
            ("link", "X", "gemini://h/x"), ("link", "X", "gemini://other/x"), ("link", "X", "gemini://h/d/b?q"),
            ("h1", "", None), ("h2", "", None), ("text", "End", None)])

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
        self.assertEqual(page["url"], base + "/", "with the new address, the game would take the link for this page")

    def test_address(self):
        base = self.serve({"/a%20b%C3%A9?q=x%20y+z": (200, {"Content-Type": "text/plain"}, b"ok")})
        page, _ = Fetcher().web(base + "/a b\u00e9?q=x y+z#part")
        self.assertEqual((page.get("text"), page["url"]), ("ok", base + "/a%20b%C3%A9?q=x%20y+z"))
        self.assertEqual(self.seen[0][1]["Host"], base[7:])
        self.assertEqual(Fetcher().web("http://127.0.0.1:x/")[0]["kind"], "error")
        self.assertEqual(Fetcher().web("http:///")[0]["kind"], "error")

    def test_host_names(self):
        for url in ("http://b%C3%BCcher.de/", "http://b\u00fccher.de/"):
            self.assertEqual(web.split(url)[0], "http://xn--bcher-kva.de/")
        for url in ("http://a%2Fb/", "http://a%0D%0Ab/", "http://a%40b/", "http://a%20b/", "http://%FF/"):
            with self.assertRaises(urls.BadURL):
                web.split(url)

    def test_standard_port_is_not_sent(self):
        """Some servers do not know themselves as example.org:443."""
        ours, theirs = socket.socketpair()
        self.addCleanup(theirs.close)
        theirs.sendall(b"HTTP/1.0 200 OK\r\n\r\nok")
        theirs.shutdown(socket.SHUT_WR)
        fetcher = unittest.mock.Mock()
        fetcher.connect.return_value = ours
        fetcher.web_tls.wrap_socket.side_effect = lambda sock, **_: unittest.mock.Mock(
            wraps=sock, makefile=sock.makefile, sendall=sock.sendall, do_handshake=lambda: None)
        web.request(fetcher, "https", "example.org", 443, "/", time.monotonic() + 5)
        self.assertIn(b"\r\nHost: example.org\r\n", theirs.recv(4096))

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
            "/odd": (200, {"Content-Type": "text/html; charset=hex"}, b"caf\xc3\xa9"),
            "/utf16": (200, html, b"\xff\xfe" + "<p>caf\u00e9".encode("utf-16-le")),
            "/utf16b": (200, {}, b"\xfe\xff" + "<p>caf\u00e9".encode("utf-16-be")),
            "/wrong": (200, {"Content-Type": "text/html; charset=UTF-8"}, b"caf\xe9"),
            "/wrong2": (200, {"Content-Type": "text/html; charset=UTF-8"}, b"<meta charset=iso-8859-2>polsk\xb1"),
            "/broken": (200, {"Content-Type": "text/html; charset=UTF-8"}, b"caf\xc3\xa9\xe9")})
        texts = {path: Fetcher().web(base + path)[0].get("text", "")
                 for path in ("/header", "/meta", "/none", "/latin", "/utf8", "/odd", "/wrong", "/wrong2", "/broken", "/utf16", "/utf16b")}
        self.assertTrue(texts["/header"].endswith("\u043c\u0438\u0440"))
        self.assertTrue(texts["/meta"].endswith("\u732b\ufffd"))
        self.assertEqual(texts["/none"], "caf\u00e9 \u201cx\u201d")
        self.assertEqual(texts["/latin"], "\u201cx\u201d")
        self.assertEqual((texts["/utf8"], texts["/odd"]), ("caf\u00e9", "caf\u00e9"))
        self.assertEqual((texts["/wrong"], texts["/broken"]), ("caf\u00e9", "caf\u00e9\ufffd"))
        self.assertEqual((texts["/utf16"], texts["/utf16b"]), ("<p>caf\u00e9", "<p>caf\u00e9"))
        self.assertTrue(texts["/wrong2"].endswith("polsk\u0105"))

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

    def test_unknown_pictures(self):
        base = self.serve({"/a.webp": (200, {"Content-Type": "image/webp"}, b"RIFF\x04\0\0\0WEBPVP8 "),
                           "/a.gif": (200, {"Content-Type": "image/gif"}, b"GIF89a")})
        page, blob = Fetcher().web(base + "/a.webp")
        self.assertEqual((page["kind"], page["url"], blob), ("external", base + "/a.webp", None))
        self.assertEqual(Fetcher().web(base + "/a.gif")[0]["kind"], "error", "damaged, not unknown")

    def test_bad_addresses(self):
        for address in ("http://[x/", "http://h:port/", "http://[::1", "gemini://[x/", "nex://[x/", "gopher://[x/"):
            page = (Fetcher().web if address.startswith("http") else Fetcher().fetch)(address)[0]
            self.assertEqual(page["kind"], "error", address)
            self.assertIn("ddress", page["message"])

    def test_answered(self):
        """Tells a server that says no from one that is not there."""
        base = self.serve({})
        self.assertTrue(Fetcher().web(base + "/gone")[0]["answered"])
        self.assertNotIn("answered", Fetcher().web("http://127.0.0.1:1/")[0])

    def test_guess(self):
        """A guessed address is given up sooner, because many web servers ignore the Gopher port."""
        limits = []

        class Silent(Fetcher):
            def connect(self, host, port, deadline, patience=10):
                limits.append(patience)
                raise OSError("silence")
        Silent().fetch("gopher://h/")
        Silent().fetch("gopher://h/", guess=True)
        self.assertEqual(limits, [10, 3])

    def test_patience(self):
        """Only connecting has a short limit; after that, servers may think for a while."""
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        sock = Fetcher().connect("127.0.0.1", server.getsockname()[1], time.monotonic() + 20)
        self.addCleanup(sock.close)
        self.assertGreater(sock.gettimeout(), 15)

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
                           "/broken": packed("gzip", b"hello"), "/br": packed("br", b"hello"), "/odd": packed("UTF-8", b"hello")})
        f = Fetcher()
        self.assertEqual([f.web(base + p)[0].get("text") for p in ("/gzip", "/deflate", "/raw")], ["hello"] * 3)
        self.assertIn("larger than 4 MB", f.web(base + "/bomb")[0]["message"])
        self.assertEqual([f.web(base + p)[0].get("kind") for p in ("/broken", "/br")], ["error"] * 2)
        self.assertEqual(f.web(base + "/odd")[0].get("text"), "hello", "some servers write the character set there")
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
        with tempfile.TemporaryDirectory() as tmp:
            context, certificate = self.make_certificate(tmp)
            f = Fetcher()
            f.web_tls.load_verify_locations(certificate)
            start = b"HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n"
            for name, scheme, first, rest in (
                    ("headers", "http", start, b"X: y\r\n"), ("body", "http", start + b"\r\n", b"x"),
                    ("body", "https", start + b"\r\n", b"x"), ("handshake", "https", None, b"\x16")):
                with self.subTest(name, scheme=scheme):
                    self.check_slow(f, scheme, context if first and scheme == "https" else None, first or b"", rest)

    def check_slow(self, fetcher, scheme, context, first, rest):
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def drip():
            sock, _ = server.accept()
            try:
                if context:
                    sock = context.wrap_socket(sock, server_side=True)
                sock.sendall(first)
                for byte in (b"\x16\x03\x03\x3f\xff\x02" if not first else b"") + rest * 40:
                    sock.sendall(bytes([byte]))
                    time.sleep(0.1)
            except OSError:
                pass
            sock.close()
        threading.Thread(target=drip, daemon=True).start()
        began = time.monotonic()
        with unittest.mock.patch("smolhelper.web.TIMEOUT", 1), unittest.mock.patch("threading.excepthook") as hook:
            page, _ = fetcher.web(f"{scheme}://127.0.0.1:{server.getsockname()[1]}/")
        self.assertIn("too long", page.get("message", ""))
        self.assertLess(time.monotonic() - began, 2.5)
        hook.assert_not_called()

    def test_big_download(self):
        """What cannot be shown is known from the headers, so it is not downloaded."""
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        stop = threading.Event()
        self.addCleanup(stop.set)

        def answer():
            sock, _ = server.accept()
            with sock:
                sock.recv(4096)
                sock.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: application/zip\r\nContent-Length: 50000000\r\n\r\nPK")
                stop.wait(10)
        threading.Thread(target=answer, daemon=True).start()
        with unittest.mock.patch("smolhelper.web.TIMEOUT", 2):
            page, _ = Fetcher().web(f"http://127.0.0.1:{server.getsockname()[1]}/a.zip")
        self.assertEqual(page["kind"], "external")

    @staticmethod
    def make_certificate(folder):
        """Return (server context, certificate file) for 127.0.0.1."""
        pem = os.path.join(folder, "c.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", pem, "-out", pem + ".crt"],
                       check=True, capture_output=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(pem + ".crt", pem)
        return context, pem + ".crt"

    def test_certificate(self):
        with tempfile.TemporaryDirectory() as tmp:
            context, certificate = self.make_certificate(tmp)
            base = self.serve({"/": (200, {"Content-Type": "text/plain"}, b"ok")}, context)
            f = Fetcher()
            page, _ = f.web(base + "/")
            self.assertEqual((page["kind"], self.seen), ("error", []))
            self.assertIn("certificate", page["message"])
            self.assertNotIn("code", page, "the game would offer to trust it")
            f.web_tls.load_verify_locations(certificate)
            self.assertEqual(f.web(base + "/")[0].get("text"), "ok")


if __name__ == "__main__":
    unittest.main()
