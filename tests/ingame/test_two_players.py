"""One real server and two real clients. Takes about a minute."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rig import Client, FakeGopher, Rig, serve_http  # noqa: E402
from test_web import PAGES  # noqa: E402

STANDING = "(function() for _, o in ipairs(place.objects) do if not o:get_pos() then return false end end " \
           "return #place.objects > 0 end)()"
# Signposts over bridges follow each player's own history, so only they see them.
PRIVATE_SIGNS = "(function() for _, o in ipairs(s.signposts) do local seen = o:get_observers() " \
                "if not seen or not seen[p:get_player_name()] or next(seen, next(seen)) then return false end end " \
                "return #s.signposts end)()"


# Who sees the picture on the first thing?
SEEN_BY = "(function() local names = {} for name, object in pairs(place.exhibits[1].screen.objects) do " \
          "local seen = object:get_observers() if object:get_pos() and seen[name] and not next(seen, next(seen)) then " \
          "names[#names + 1] = name end end table.sort(names) return table.concat(names, ' ') end)()"


class TwoPlayers(unittest.TestCase):
    def test_sharing_pictures(self):
        """Everybody on the island sees a picture, but not before their client has it."""
        rig, web = Rig(), serve_http({**PAGES, "/": (200, {}, b"<img src='/moving.gif'>")})
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        self.addCleanup(rig.stop)
        rig.start_server()
        url = f"http://127.0.0.1:{web.server_address[1]}/"
        alice, bob = Client(rig, "alice"), Client(rig, "bob")
        alice.run(f'N.open(p, "{url}")')
        rig.wait_for(lambda: alice.get("place.page.url") == url, 20, "alice to arrive")
        alice.run("s.last_click = nil N.activate(p, s.place.exhibits[1])")
        rig.wait_for(lambda: alice.get("place.exhibits[1].screen ~= nil") == "true", 20, "the screen")
        self.assertEqual(alice.get(SEEN_BY), "alice")
        bob.run(f'N.open(p, "{url}")')
        rig.wait_for(lambda: bob.get("place.page.url") == url, 20, "bob to arrive")
        rig.wait_for(lambda: alice.get(SEEN_BY) == "alice bob", 20, "bob to get the picture")
        # With both there, a new one goes to both.
        alice.act("reload")
        rig.wait_for(lambda: alice.get("place.waiting == nil") == "true", 20, "the island to be back")
        bob.run("s.last_click = nil N.activate(p, s.place.exhibits[1])")
        rig.wait_for(lambda: bob.get("place.exhibits[1].screen ~= nil") == "true", 20, "the screen")
        rig.wait_for(lambda: bob.get(SEEN_BY) == "alice bob", 20, "alice to get the picture")
        # Who comes back as a new client has to get it again.
        bob.leave()
        bob.dir.rename(bob.dir.with_name("bob-before"))
        bob = Client(rig, "bob")
        bob.run(f'N.open(p, "{url}")')
        rig.wait_for(lambda: bob.get("place.page.url") == url, 20, "bob to arrive again")
        rig.wait_for(lambda: bob.get(SEEN_BY) == "alice bob", 20, "bob to get the picture again")
        time.sleep(1)
        for log in ("server.log", "alice.log", "bob.log"):
            self.assertNotIn("Could not load image", (rig.dir / log).read_text(), log)
        self.assertNotIn("ERROR", (rig.dir / "server.log").read_text())

    def test_sharing_islands(self):
        rig, gopher = Rig(), FakeGopher()
        self.addCleanup(gopher.server_close)
        self.addCleanup(gopher.shutdown)
        self.addCleanup(rig.stop)
        rig.start_server()
        alice, bob = Client(rig, "alice"), Client(rig, "bob")
        both_here = 'return tostring(N.state(PL("alice")).place == N.state(PL("bob")).place)'

        self.assertNotEqual(alice.cell, bob.cell, "everybody starts on a trail of their own")

        alice.open(gopher.url, "/")
        bob.open(gopher.url, "/")
        self.assertEqual(rig.lua(both_here), "true", "the same address is the same island")
        meeting = alice.cell
        self.assertEqual((alice.get(PRIVATE_SIGNS), bob.get(PRIVATE_SIGNS)), ("1", "1"))

        bob.open(gopher.url, "/1/b")
        alice.open(gopher.url, "/1/a")
        self.assertNotEqual(alice.cell, bob.cell, "paths can split")

        alice.walk(-1, "/")
        bob.walk(-1, "/")
        self.assertEqual((alice.cell, bob.cell), (meeting, meeting), "both bridges lead back to the meeting place")

        bob.run("p:set_pos(center + vector.new(6, -0.5, -3))")
        time.sleep(1)
        alice.act("reload")
        self.assertEqual(rig.lua(both_here), "true")
        self.assertEqual(bob.get("vector.round(p:get_pos() - place.plot.center).x"), "6", "a reload moves nobody")
        self.assertEqual(bob.get(STANDING), "true")

        bob.click_link(4)
        bob.expect("/1/4")
        alice.leave()
        self.assertEqual((bob.path, bob.get(STANDING)), ("/1/4", "true"))
        bob.act("back")
        self.assertEqual((bob.path, bob.cell), ("/", meeting))
        self.assertIsNone(rig.server.poll(), "the server is still running")
        self.assertNotIn("ERROR", (rig.dir / "server.log").read_text())


if __name__ == "__main__":
    unittest.main()
