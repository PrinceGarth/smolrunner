"""Data saved under the old name is carried over, and the right copy of the game starts."""
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

launcher = runpy.run_path(str(Path(__file__).resolve().parent.parent / "smolrunner"))


class CarryOver(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old, self.new = Path(tmp.name, "gophervr"), Path(tmp.name, "smolrunner")

    def save_old(self):
        (self.old / "world").mkdir(parents=True)
        (self.old / "helper").mkdir()
        (self.old / "helper/trust.json").write_text('{"host:1965": "ab"}')
        (self.old / "luanti.conf").write_text("fov = 90\ngophervr_token = old\nsecure.http_mods = gophervr\n")
        (self.old / "world/world.mt").write_text("gameid = gophervr\nworld_name = gophervr\nbackend = dummy\n")
        with closing(sqlite3.connect(self.old / "world/mod_storage.sqlite")) as db, db:
            db.execute("CREATE TABLE entries (modname TEXT, key BLOB, value BLOB, PRIMARY KEY (modname, key))")
            db.execute("INSERT INTO entries VALUES ('gophervr', ?, ?)", (b"bookmarks:me", b"return {}"))

    def entries(self, data):
        with closing(sqlite3.connect(data / "world/mod_storage.sqlite")) as db:
            return db.execute("SELECT * FROM entries").fetchall()

    def test_carry_over(self):
        self.save_old()
        launcher["carry_over"](self.old, self.new)
        self.assertEqual(self.entries(self.new), [("smolrunner", b"bookmarks:me", b"return {}")])
        self.assertEqual((self.new / "helper/trust.json").read_text(), '{"host:1965": "ab"}')
        self.assertEqual((self.new / "world/world.mt").read_text(),
                         "gameid = smolrunner\nworld_name = smolrunner\nbackend = dummy\n")
        self.assertEqual((self.new / "luanti.conf").read_text(), "fov = 90\nsecure.http_mods = gophervr\n")
        self.assertEqual(self.new.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.entries(self.old), [("gophervr", b"bookmarks:me", b"return {}")], "the original stays")
        self.assertEqual({p.name for p in self.old.parent.iterdir()}, {"gophervr", "smolrunner"}, "nothing left behind")

    def test_never_overwrites(self):
        self.save_old()
        self.new.mkdir()
        launcher["carry_over"](self.old, self.new)
        self.assertEqual(list(self.new.iterdir()), [])

    def test_nothing_to_carry_over(self):
        launcher["carry_over"](self.old, self.new)
        self.assertFalse(self.new.exists())


class OwnGame(unittest.TestCase):
    """Luanti prefers an installed game, such as one from ContentDB, over one with the same ID from the launcher."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.link = self.data / "games/smolrunner_launcher"

    def check_link(self):
        launcher["prepare_game"](self.data)
        self.assertTrue(self.link.is_symlink())
        self.assertEqual(self.link.resolve(), launcher["ROOT"] / "games/smolrunner")
        self.assertEqual(list(self.link.parent.iterdir()), [self.link], "nothing left behind")

    def test_new(self):
        self.check_link()
        self.check_link()

    def test_moved_repository(self):
        self.link.parent.mkdir()
        self.link.symlink_to(self.data / "gone")
        self.check_link()

    def test_old_world(self):
        world = self.data / "world/world.mt"
        world.parent.mkdir()
        world.write_text("gameid = smolrunner\nworld_name = smolrunner\nbackend = dummy\n")
        for _ in range(2):
            launcher["prepare_game"](self.data)
            self.assertEqual(world.read_text(), "gameid = smolrunner_launcher\nworld_name = smolrunner\nbackend = dummy\n")

    def test_real_folder_kept(self):
        self.link.mkdir(parents=True)
        (self.link / "mine").write_text("x")
        with self.assertRaises(SystemExit) as e:
            launcher["prepare_game"](self.data)
        self.assertIn(str(self.link), str(e.exception))
        self.assertEqual((self.link / "mine").read_text(), "x")


if __name__ == "__main__":
    unittest.main()
