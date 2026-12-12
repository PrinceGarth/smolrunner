"""Web pages in a real client, with and without the helper. Takes about two minutes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rig import Client, Rig, serve_http  # noqa: E402
from test_protocols import STANDS_AS  # noqa: E402

PAGES = {
    "/": (200, {}, b"<title>Home &amp; garden</title><p>Welcome to <a href='one.html'>one</a> and "
                   b"<a href='two.html'>two</a>.</p>"),
    "/two.html": (200, {}, b"<h1>Second</h1><a href='/'>Back</a>"),
    "/read.html": (200, {}, b"<p>Only text in a caf\xe9</p>"),
    "/find": (200, {}, b"<form action='/s'><input type=hidden name=l value=en><input name=q></form>"),
    "/s?l=en&q=gopher+holes": (200, {}, b"".join(b"<p><a href='/r%d'>Result %d</a>" % (i, i) for i in range(30))),
    "/go": (200, {}, b"<meta http-equiv=refresh content='0; URL=/two.html'>"),
    "/moved": (302, {"Location": "/deep/er.html"}, b""),
    "/deep/er.html": (200, {}, b"<a href='../two.html'>Two</a>"),
    "/a.gif": (200, {"Content-Type": "image/gif"}, b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9"
                                                   b"\x04\x00\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00"
                                                   b"\x02\x02D\x01\x00;"),
}


class Game(unittest.TestCase):
    options = {}

    @classmethod
    def setUpClass(cls):
        if cls is Game or cls is WebPages:
            raise unittest.SkipTest("only a base for others")
        cls.rig = Rig()
        cls.addClassCleanup(cls.rig.stop)
        cls.rig.start_server(**cls.options)
        cls.player = Client(cls.rig, "alice")
        cls.web = serve_http(PAGES)
        cls.addClassCleanup(cls.web.server_close)
        cls.addClassCleanup(cls.web.shutdown)
        cls.host = f"127.0.0.1:{cls.web.server_address[1]}"
        cls.base = f"http://{cls.host}"

    def tearDown(self):
        self.player.run('core.close_formspec(p:get_player_name(), "")')  # or it would catch the next click
        errors = [line for line in (self.rig.dir / "server.log").read_text().splitlines() if "ERROR" in line]
        self.assertEqual(errors, [])

    def open(self, address):
        self.player.run(f'N.open(p, "{address}")')

    def expect_address(self, url):
        def here():
            return self.player.get("s.history[s.index].url")
        self.rig.wait_for(lambda: here() == url, 20, f"{url} (is at {here()})")


class WebPages(Game):
    """What works the same with and without the helper."""

    def test_page(self):
        self.open(self.base + "/")
        self.expect_address(self.base + "/")
        self.assertEqual(self.player.get("place.page.title"), "Home & garden")
        self.assertEqual(self.player.get(STANDS_AS % "places"), "2")
        self.player.click_link(2)
        self.expect_address(self.base + "/two.html")

    def test_inline_link(self):
        self.open(self.base + "/")
        self.expect_address(self.base + "/")
        self.player.act("read")
        self.player.expect_window("<action name=l1_4>two</action>")
        self.player.run('FIELDS(p:get_player_name(), {body = "action:l1_4"})')
        self.expect_address(self.base + "/two.html")

    def test_text_only(self):
        self.open(self.base + "/read.html")
        self.player.expect_window("Only text in a café")
        self.player.expect_window("Open in web browser")

    def test_search_form(self):
        self.open(self.base + "/find")
        self.expect_address(self.base + "/find")
        self.player.click_link(1)
        self.player.expect_window("Search 127.0.0.1")
        self.player.type_and_enter("gopher holes")
        self.expect_address(self.base + "/s?l=en&q=gopher+holes")
        self.assertEqual(self.player.get(STANDS_AS % "spiral"), "30")

    def test_forwarding_page(self):
        self.open(self.base + "/go")
        self.expect_address(self.base + "/two.html")

    def test_missing_page(self):
        self.open(self.base + "/missing")
        self.player.expect_window("404")


class WithoutHelper(WebPages):
    options = {"helper": False}

    def test_picture(self):
        self.open(self.base + "/a.gif")
        self.player.expect_window("This cannot be shown here.")

    def test_needs_helper(self):
        self.open("gopher://x/")
        self.player.expect_window("needs the smolrunner helper")

    def test_default_scheme(self):
        self.open(self.host + "/")
        self.player.expect_window(f"https://{self.host}/")


class WithHelper(WebPages):
    def test_gif(self):
        self.open(self.base + "/a.gif")
        self.player.expect_window("image[")

    def test_redirect(self):
        """Only the helper knows where a redirect leads, and with it where links start."""
        self.open(self.base + "/moved")
        self.expect_address(self.base + "/deep/er.html")
        self.player.click_link(1)
        self.expect_address(self.base + "/two.html")


class WithoutNetwork(Game):
    options = {"helper": False, "http": False}

    def test_explained(self):
        self.assertIn("secure.http_mods", self.player.get("place.page.sign"))
        self.open(self.base + "/")
        self.player.expect_window("secure.http_mods")


if __name__ == "__main__":
    unittest.main()
