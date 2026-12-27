"""Web pages in a real client, with and without the helper. Takes about two minutes."""
import json
import sys
import time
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
    "/moving.gif": (200, {"Content-Type": "image/gif"}, b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\x00\x00\x00\xff\x00"
                    + b"".join(b"!\xf9\x04\x00\x14\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02" + pixel
                               + b"\x01\x00" for pixel in (b"D", b"L")) + b";"),
    "/note": (200, {}, b"<p><a href=two.html>A file without an ending</a>"),
    "/linked": (200, {}, b"<a href='/two.html'><img src='/moving.gif'></a>"),
}

SCREENS = "(function() local n = 0 for _, o in ipairs(place.objects) do " \
          "if o:get_pos() and o:get_luaentity().name == 'smolrunner:screen' then n = n + 1 end end return n end)()"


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

    def test_file_without_ending(self):
        """It looks like a folder that the server forwarded to."""
        self.open(self.base + "/note")
        self.expect_address(self.base + "/note")
        self.player.click_link(1)
        self.expect_address(self.base + "/two.html")

    def test_wrong_address_without_scheme(self):
        """The server that answered knows best what is wrong."""
        self.refuse_gopher()
        self.open(self.host + "/nothing-here")
        self.player.expect_window("404")
        self.player.expect_window(self.base + "/nothing-here")

    def test_daylight(self):
        """The game sets the light itself, because the engine takes long for it."""
        self.open(self.base + "/")
        self.expect_address(self.base + "/")
        self.assertEqual(self.player.get("""(function()
            local least = 15
            for x = -8, 8 do for z = -8, 8 do
                local pos = vector.offset(place.plot.center, x, 0, z)
                if core.get_node(pos).name == "air" then least = math.min(least, core.get_node_light(pos, 0.5)) end
            end end
            return least end)()"""), "15")

    def refuse_gopher(self):
        self.rig.lua("""smoltest_page, smoltest_tried = smolrunner.fetcher.page, ""
            smolrunner.fetcher.page = function(url, query, accept, callback, guess)
                smoltest_tried = smoltest_tried .. url:match("^%a+") .. " "
                if url:find("^gopher:") then  -- a web server has nothing on that port
                    return callback({kind = "error", url = url, message = "refused"})
                end
                smoltest_page(url, query, accept, callback, guess)
            end""")
        self.addCleanup(self.rig.lua, "smolrunner.fetcher.page = smoltest_page")

    def test_address_without_scheme(self):
        """One kind of server after the other is tried. This one only speaks plain HTTP."""
        self.refuse_gopher()
        self.open(self.host + "/two.html")
        self.expect_address(self.base + "/two.html")
        helper = self.options.get("helper", True)
        self.assertEqual(self.player.get("smoltest_tried"), ("gopher " if helper else "") + "https http ")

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

    def click_there(self, test, history=1):
        """Click the first thing for which the Lua test(e) is true, on the island of a history entry."""
        self.player.run(f"""s.last_click = nil
            for _, object in ipairs(s.history[{history}].place.objects) do
                local e = object:get_luaentity().exhibit
                if e and ({test}) then return object:get_luaentity():on_rightclick(p) end
            end
            error("nothing to click")""")

    def test_things_on_other_islands(self):
        """They belong to the page of their own island."""
        PAGES["/far"] = (200, {}, b"<title>Far</title><a href='/'>x</a><p>Words of far" + b"".join(
            b"<p><a href='/n%d'>x</a>" % i for i in range(125)))
        self.addCleanup(PAGES.pop, "/far")
        self.open(self.base + "/far")
        self.expect_address(self.base + "/far")
        at = int(self.player.get("s.index"))
        self.open(self.base + "/two.html")
        self.expect_address(self.base + "/two.html")
        for test in ("e.line", "e.action == 'read'"):
            self.player.run('FORM["alice"] = nil')
            self.click_there(test, at)
            self.player.expect_window("Words of far")
            self.player.run('core.close_formspec("alice", "")')
        # These are about the page the player is on, so they do nothing from afar.
        for action in ("reload", "bookmark"):
            self.click_there(f"e.action == '{action}'", at)
        self.assertEqual(self.player.get("place.waiting == nil and #smolrunner.home.bookmarks('alice')"), "0")
        self.click_there("e.part", at)
        self.expect_address(self.base + "/far")
        self.assertEqual(self.player.get("s.history[s.index].part"), "2")

    def test_menus(self):
        """Big menus of a site are on the next island, not around the visitor."""
        menu = b"".join(b"<li><a href='/m%d'>m</a>" % i for i in range(30))
        PAGES["/wiki"] = (200, {}, b"<title>Wiki</title><nav>" + menu + b"</nav><main><p>" + b"Text " * 60
                          + b"<a href='/two.html'>The link</a></main>")
        self.addCleanup(PAGES.pop, "/wiki")
        self.open(self.base + "/wiki")
        self.expect_address(self.base + "/wiki")
        names = "(function() local out = {} for i, e in ipairs(place.exhibits) do out[i] = e.name or '-' end return table.concat(out, '|') end)()"
        seen = self.player.get(names)
        self.assertIn("The link", seen)
        self.assertTrue(seen.endswith("|Menus of this site (30)"), seen)
        self.click_there("e.part", int(self.player.get("s.index")))
        self.rig.wait_for(lambda: self.player.get("s.history[s.index].part") == "2", 10, "the menus")
        self.rig.wait_for(lambda: self.player.get(names).count("m") >= 30, 10, "the menu links")

    def test_foreign_links(self):
        """Links for other programs show their address, without asking any server."""
        PAGES["/other"] = (200, {}, b"<p><a href='mailto:me%2Bx@h.org?subject=Hi'>Mail me</a><p><a href='foo:bar baz'>Foo</a>")
        self.addCleanup(PAGES.pop, "/other")
        self.open(self.base + "/other")
        self.expect_address(self.base + "/other")
        self.player.click_link(1)
        self.player.expect_window(";me+x@h.org]")
        self.player.run('core.close_formspec("alice", "")')
        time.sleep(1)
        self.player.click_link(2)
        self.player.expect_window(";foo:bar%20baz]")
        self.open("spartan://h/")
        self.player.expect_window(";spartan://h/]")
        self.expect_address(self.base + "/other")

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


    def test_reload(self):
        """The island dissolves and comes back with the new page; the player stays where they are."""
        self.addCleanup(PAGES.pop, "/news")
        PAGES["/news"] = (200, {}, b"<title>Old</title><a href='/'>1</a>")
        self.open(self.base + "/news")
        self.expect_address(self.base + "/news")
        self.player.run("""p:set_pos(center + vector.new(3, -0.5, -5))
            LOWEST, GONE = 0, false
            core.register_globalstep(function()
                local p = PL("alice")
                if not p or not center then return end
                LOWEST = math.min(LOWEST, p:get_pos().y - center.y)
                GONE = GONE or core.get_node(vector.offset(center, 3, -1, -5)).name == "air"
            end)""")
        PAGES["/news"] = (200, {}, b"<title>New</title>" + b"".join(b"<p><a href='/%d'>x</a>" % i for i in range(3)))
        self.player.click_control("reload")
        self.rig.wait_for(lambda: self.player.get("place.page.title") == "New", 20, "the new page")
        self.rig.wait_for(lambda: self.player.get("place.waiting == nil") == "true", 20, "the island to be back")
        time.sleep(1)
        self.assertEqual(self.rig.lua("return GONE"), "true")
        self.assertGreater(float(self.rig.lua("return LOWEST")), -0.7)
        self.assertEqual(self.player.get(STANDS_AS % "places"), "3")
        self.assertEqual(self.player.get("#s.history == s.index and #place.objects > 0"), "true")
        self.assertEqual(self.player.get("p:get_physics_override().gravity"), "1")

        # A page that cannot be loaded leaves the island alone.
        PAGES["/news"] = (404, {}, b"")
        self.player.act("reload")
        self.player.expect_window("404")
        self.assertEqual(self.player.get("place.page.title"), "New")
        self.assertEqual(self.player.get("#place.objects > 0 and place.waiting == nil"), "true")


    def test_bookmark_button(self):
        """It shows what a click would do, for each player."""
        seen = ("(function() for _, o in ipairs(place.objects) do local e = o:get_luaentity().exhibit "
                "if e and e.action == 'bookmark' and o:get_observers().alice then "
                "return o:get_properties().wield_item end end end)()")
        self.open(self.base + "/two.html")
        self.expect_address(self.base + "/two.html")
        self.assertEqual(self.player.get(seen), "smolrunner:icon_bookmark")
        self.player.click_control("bookmark")
        self.rig.wait_for(lambda: self.player.get(seen) == "smolrunner:icon_unbookmark", 10, "the other button")
        self.assertEqual(self.player.get("#smolrunner.home.bookmarks('alice')"), "1")
        time.sleep(1)
        self.player.click_control("bookmark")
        self.rig.wait_for(lambda: self.player.get(seen) == "smolrunner:icon_bookmark", 10, "the first button")
        self.assertEqual(self.player.get("#smolrunner.home.bookmarks('alice')"), "0")


class History(Game):
    options = {"helper": False}

    def rejoin(self):
        self.player.leave()
        self.player.dir.rename(self.player.dir.with_name(f"before{time.monotonic_ns()}"))
        type(self).player = Client(self.rig, "alice")

    def test_not_kept_on_servers(self):
        """The host could read there which pages everybody visited."""
        saved = "p:get_meta():get_string('smolrunner:history')"
        self.rejoin()  # the other test may have saved something
        self.open(self.base + "/two.html")
        self.expect_address(self.base + "/two.html")
        self.assertEqual(self.player.get(saved), "")
        # What an earlier version saved is erased.
        self.player.run("p:get_meta():set_string('smolrunner:history', "
                        "core.serialize({{url = 'http://old/', title = 'Old', part = 1}}))")
        self.rejoin()
        self.assertEqual(self.player.get(saved), "")
        self.assertEqual(self.player.get("#s.history"), "1")

    def test_bookmark_note(self):
        """Bookmarks are kept on servers too, so players must know who can read them."""
        note = "The host of this server can read your bookmarks."
        self.rig.lua("smoltest_chat, smoltest_single = core.chat_send_player, core.is_singleplayer; "
                     "core.chat_send_player = function(_, text) smoltest_said = smoltest_said .. text end")
        self.addCleanup(self.rig.lua, "core.chat_send_player, core.is_singleplayer = smoltest_chat, smoltest_single")
        self.open(self.base + "/two.html")
        self.expect_address(self.base + "/two.html")
        for single in ("false", "true"):
            self.rig.lua(f"smoltest_said = '' core.is_singleplayer = function() return {single} end")
            check = self.assertIn if single == "false" else self.assertNotIn
            sign = "smolrunner.home.bookmarks_page('alice').sign or ''"
            check(note, self.player.get(sign))
            self.player.act("bookmark")
            said = self.player.get("smoltest_said")
            self.assertIn("Bookmarked: ", said)
            check(note, said)
            check(note, self.player.get(sign))
            self.rig.lua("smoltest_said = ''")
            self.player.act("bookmark")
            said = self.player.get("smoltest_said")
            self.assertIn("Bookmark removed: ", said)
            self.assertNotIn(note, said)

    def test_history_stays(self):
        self.rig.lua("smoltest_real = core.is_singleplayer; core.is_singleplayer = function() return true end")
        self.addCleanup(self.rig.lua, "core.is_singleplayer = smoltest_real")
        self.rejoin()
        for path in ("/", "/two.html"):
            self.open(self.base + path)
            self.expect_address(self.base + path)
        self.rejoin()
        urls = "(function() local out = {} for i, e in ipairs(s.history) do out[i] = e.url end return table.concat(out, ' ') end)()"
        home = "about:home"
        self.assertEqual(self.player.get(urls), f"{home} {self.base}/ {self.base}/two.html {home}")
        self.expect_address(home)
        self.player.act("back")
        self.expect_address(self.base + "/two.html")
        self.player.act("back")
        self.expect_address(self.base + "/")
        self.player.act("forward")
        self.player.act("forward")
        self.expect_address(home)
        self.player.run('for _, f in ipairs(core.registered_on_player_receive_fields) do if f(p, "", {clear = "x"}) then break end end')
        self.assertEqual(self.player.get(urls), home)
        self.assertEqual(self.player.get("s.index .. ' ' .. #s.signposts"), "1 0")


class WithoutHelper(WebPages):
    options = {"helper": False}

    def test_address_after_redirect(self):
        """Luanti does not know it, so the page has to tell."""
        PAGES["/random"] = (302, {"Location": "/wiki/Cat"}, b"")
        PAGES["/wiki/Cat"] = (200, {}, b"<title>Cat</title><link rel=canonical href='/wiki/Cat'><a href='/'>x</a>")
        self.addCleanup(PAGES.pop, "/random")
        self.addCleanup(PAGES.pop, "/wiki/Cat")
        self.open(self.base + "/random")
        self.expect_address(self.base + "/wiki/Cat")

    def test_picture(self):
        self.open(self.base + "/a.gif")
        self.player.expect_window("with the smolrunner helper")

    def test_needs_helper(self):
        self.open("gopher://x/")
        self.player.expect_window("needs the smolrunner helper")

    def test_room_for_islands(self):
        """The world has an end, so trails that nobody is on make room for new ones."""
        self.open(self.base + "/")
        self.expect_address(self.base + "/")
        self.rig.lua("""
            local scene = smolrunner.scene
            smoltest_columns, scene.COLUMNS, smoltest_places = scene.COLUMNS, 4, {}
            local function another(n)
                if n == 0 then return end
                scene.create({key = "other " .. n, page = {url = "http://other/" .. n, title = "x", lines = {}},
                    part = 1, name = "nobody"}, function(place)
                        table.insert(smoltest_places, place)
                        another(n - 1)
                    end)
            end
            another(12)""")
        self.addCleanup(self.rig.lua, "smolrunner.scene.COLUMNS = smoltest_columns")
        self.rig.wait_for(lambda: self.rig.lua("return #smoltest_places") == "12", 60, "the islands")
        self.assertEqual(self.rig.lua("""local most = 0
            for _, place in ipairs(smoltest_places) do most = math.max(most, place.plot.column) end return most"""), "3")
        left = """local n = 0
            for _, place in ipairs(smoltest_places) do n = n + (smolrunner.scene.is_valid(place) and 1 or 0) end return n"""
        self.assertIn(self.rig.lua(left), ("2", "3"))
        # Those in nobody's history are forgotten once they are too old to be shown again.
        self.rig.lua("for _, place in ipairs(smoltest_places) do place.built = 0 end smolrunner.scene.tidy()")
        self.assertEqual(self.rig.lua(left), "0")
        self.assertEqual(self.player.get("smolrunner.scene.is_valid(place) and #place.objects > 0"), "true")
        for entry in ("s.history[s.index]", "s.history[s.index - 1]"):
            self.assertEqual(self.player.get(f"smolrunner.scene.is_valid({entry}.place)"), "true")

    def test_no_server(self):
        self.open("127.0.0.1:1/")
        self.player.expect_window("https://127.0.0.1:1/")


class WithHelper(WebPages):
    def test_no_server(self):
        self.open("127.0.0.1:1/")
        self.player.expect_window("gopher://127.0.0.1:1/")

    def test_gif(self):
        self.open(self.base + "/a.gif")
        self.player.expect_window("image[")

    def test_moving_gif(self):
        self.open(self.base + "/linked")
        self.expect_address(self.base + "/linked")
        self.player.run('FORM["alice"] = nil')
        self.player.click_link(2)
        self.rig.wait_for(lambda: self.player.get("place.exhibits[2].screen ~= nil") == "true", 20, "the screen")
        self.assertEqual(self.player.get('FORM["alice"]'), "nil", "the first click opens no window")
        self.assertEqual(self.player.get(SCREENS), "1")
        # The second one shows it large, without loading it again.
        moving = PAGES.pop("/moving.gif")
        self.addCleanup(PAGES.__setitem__, "/moving.gif", moving)
        time.sleep(1)
        self.player.click_link(2)
        self.player.expect_window("animated_image[")
        self.player.expect_window(";2;200]")
        self.player.run('core.close_formspec("alice", "")')
        # Objects that the engine drops come back with the screen.
        self.player.run("s.place.objects[1]:remove()")
        self.rig.wait_for(lambda: self.player.get("place.objects[1]:get_pos() ~= nil") == "true", 10, "the objects")
        self.assertEqual(self.player.get(SCREENS), "1")
        self.player.act("reload")
        self.rig.wait_for(lambda: self.player.get("place.waiting == nil") == "true", 20, "the island to be back")
        self.assertEqual(self.player.get(SCREENS), "0", "a reload starts afresh")

    def test_pictures_without_clicks(self):
        """Off at first; then only for pictures of the same site."""
        asked = []

        class Pages(dict):
            def get(self, path, default=None):
                asked.append(path)
                return super().get(path, default)
        other = serve_http(Pages({"/b.gif": PAGES["/a.gif"]}))
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        PAGES["/mixed"] = (200, {}, b"<img src='/a.gif'><img src='/gone.gif'><img src='http://127.0.0.1:%d/b.gif'>"
                                    b"<img src='/moving.gif'>" % other.server_address[1])
        self.addCleanup(PAGES.pop, "/mixed")
        self.open(self.base + "/mixed")
        self.expect_address(self.base + "/mixed")
        time.sleep(2)
        self.assertEqual(self.player.get(SCREENS), "0")
        toggle = 'for _, f in ipairs(core.registered_on_player_receive_fields) do if f(p, "", {pictures = "%s"}) then break end end'
        self.player.run(toggle % "true")
        self.addCleanup(self.player.run, toggle % "false")
        self.rig.wait_for(lambda: self.player.get(SCREENS) == "2", 20, "two screens")
        time.sleep(1)
        self.assertEqual(self.player.get("place.exhibits[1].screen and place.exhibits[4].screen and not place.exhibits[3].screen"), "true")
        self.assertEqual(asked, [])
        self.player.act("reload")
        self.rig.wait_for(lambda: self.player.get("place.waiting == nil and " + SCREENS) == "2", 20, "the screens to be back")

    def test_screen_on_another_island(self):
        self.open(self.base + "/linked")
        self.expect_address(self.base + "/linked")
        at = int(self.player.get("s.index"))
        self.open(self.base + "/two.html")
        self.expect_address(self.base + "/two.html")
        self.click_there("e.icon == 'image'", at)
        self.rig.wait_for(lambda: self.player.get(f"s.history[{at}].place.exhibits[2].screen ~= nil") == "true", 20, "the screen")
        self.expect_address(self.base + "/two.html")

    def test_many_screens(self):
        """Only the latest ones stay."""
        for i in range(14):
            PAGES[f"/p{i}.gif"] = PAGES["/a.gif"]
            self.addCleanup(PAGES.pop, f"/p{i}.gif")
        PAGES["/gallery"] = (200, {}, b"".join(b"<p><img src='/p%d.gif'>" % i for i in range(14)))
        self.addCleanup(PAGES.pop, "/gallery")
        self.open(self.base + "/gallery")
        self.expect_address(self.base + "/gallery")
        for i in range(1, 15):
            self.player.run(f"s.last_click = nil N.activate(p, s.place.exhibits[{i}])")
            self.rig.wait_for(lambda: self.player.get(f"place.exhibits[{i}].screen ~= nil") == "true", 20, "the screen")
        self.assertEqual(self.player.get(SCREENS), "12")
        self.assertEqual(self.player.get("place.exhibits[2].screen == nil and place.exhibits[3].screen ~= nil"), "true")

    def test_redirect(self):
        """Only the helper knows where a redirect leads, and with it where links start."""
        self.open(self.base + "/moved")
        self.expect_address(self.base + "/deep/er.html")
        self.player.click_link(1)
        self.expect_address(self.base + "/two.html")


class HelperNotRunning(Game):
    """A token is set, but nothing listens where the helper should be."""
    options = {"helper": False,
               "settings": "smolrunner_token = x\nsmolrunner_helper_url = http://127.0.0.1:9\n"}

    def test_web_pages_still_open(self):
        web = serve_http({"/": (200, {}, b"<title>Still here</title><p><a href=/x>x</a>")})
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        url = f"http://127.0.0.1:{web.server_address[1]}/"
        self.open(url)
        self.expect_address(url)
        self.assertEqual(self.player.get("place.page.title"), "Still here")

    def test_gopher_still_needs_the_helper(self):
        self.open("gopher://127.0.0.1:9/")
        self.player.expect_window("not running")


class SavedWorld(unittest.TestCase):
    def test_restart(self):
        """Luanti saves the map, but the islands of the last time are gone."""
        rig = Rig()
        self.addCleanup(rig.stop)
        rig.start_server(helper=False, backend="sqlite3")
        links = b"".join(b"<a href=/%d>%d</a> " % (i, i) for i in range(60))
        web = serve_http({f"/p{i}": (200, {}, links) for i in range(5)})
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        alice = Client(rig, "alice")
        for i in range(5):
            url = f"http://127.0.0.1:{web.server_address[1]}/p{i}"
            alice.run(f'N.open(p, "{url}")')
            rig.wait_for(lambda: alice.get("place.page.url") == url, 20, url)
        count = """local n = 0
            for row = %d, 5 do
                local a, b = vector.new(-50, -1, row * 100 - 50), vector.new(50, 20, row * 100 + 49)
                core.load_area(a, b)
                n = n + #core.find_nodes_in_area(a, b, {"smolrunner:floor", "smolrunner:wall", "smolrunner:trim", "smolrunner:pedestal"})
            end return n"""
        self.assertGreater(int(rig.lua(count % 1)), 1000)
        alice.leave()
        rig.restart_server()
        Client(rig, "bob")
        self.assertEqual(rig.lua(count % 1), "0")
        self.assertGreater(int(rig.lua(count % 0)), 100, "the start page")
        self.assertNotIn("ERROR", (rig.dir / "server.log").read_text())

    def test_restart_of_a_busy_server(self):
        """Clearing many old islands must not stop the game."""
        rig = Rig()
        self.addCleanup(rig.stop)
        rig.start_server(helper=False, backend="sqlite3")
        Client(rig, "alice").leave()
        rig.lua("""for column = 0, 80 do
                local p = vector.new(column * 200, 0, 900)
                core.load_area(p) core.set_node(p, {name = "smolrunner:floor"})
            end return 1""")
        rig.stop_server()
        storage = rig.world / "mod_storage/smolrunner"
        values = json.loads(storage.read_text())
        values.update({f"rows:{column}": "10" for column in range(81)})
        storage.write_text(json.dumps(values))
        rig.run_again()
        left = """local n = 0 for column = %s do
                local p = vector.new(column * 200, 0, 900)
                core.load_area(p) if core.get_node(p).name == "smolrunner:floor" then n = n + 1 end
            end return n"""
        self.assertEqual(rig.lua(left % "0, 80"), "81")
        Client(rig, "bob")
        self.assertEqual(rig.lua(left % "0, 0"), "0", "the column in use is cleared first")
        self.assertLess(float(rig.lua("return core.get_server_max_lag()")), 2)
        rig.wait_for(lambda: rig.lua(left % "0, 80") == "0", 120, "the rest to be cleared")


class WithoutNetwork(Game):
    options = {"helper": False, "http": False}

    def test_explained(self):
        self.assertIn("secure.http_mods", self.player.get("place.page.sign"))
        self.open(self.base + "/")
        self.player.expect_window("secure.http_mods")


if __name__ == "__main__":
    unittest.main()
