"""The launcher starts its own copy of the game."""
import runpy
import tempfile
import unittest
from pathlib import Path

launcher = runpy.run_path(str(Path(__file__).resolve().parent.parent / "smolrunner"))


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
        self.assertEqual(self.link.resolve(), launcher["ROOT"])
        self.assertTrue((self.link / "game.conf").is_file())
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
