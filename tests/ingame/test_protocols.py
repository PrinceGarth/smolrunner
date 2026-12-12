"""Nex and Gemini, clicked and typed in a real client. Takes about a minute."""
import ssl
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rig import Client, Rig, serve  # noqa: E402

# Whether every exhibit stands on its pedestal, where the given layout puts it.
STANDS_AS = """(function()
    local want = smolrunner.layout.%s(#place.places)
    for i, at in ipairs(place.places) do
        local pos = vector.offset(place.plot.center, math.floor(at.x + 0.5), (at.ring - 1) * 2, math.floor(at.z + 0.5))
        if math.abs(at.x - want[i].x) + math.abs(at.z - want[i].z) > 0.01 then return "other layout" end
        if core.get_node(pos).name ~= "smolrunner:pedestal" then return "no pedestal " .. i end
    end
    return #place.places
end)()"""


class Protocols(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rig = Rig()
        cls.addClassCleanup(cls.rig.stop)
        cls.rig.start_server()
        cls.player = Client(cls.rig, "alice")

    def serve(self, answer, tls=None):
        server = serve(answer, tls)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"127.0.0.1:{server.server_address[1]}"

    def tearDown(self):
        self.assertNotIn("ERROR", (self.rig.dir / "server.log").read_text())

    def address(self):
        return self.player.get("s.history[s.index].url")

    def expect_address(self, url):
        self.rig.wait_for(lambda: self.address() == url, 20, f"{url} (is at {self.address()})")

    def test_nex(self):
        base = "nex://" + self.serve(lambda path: {
            "": b"Welcome to the city\n=> stories/ Stories\n=> about.txt About\n",
            "stories/": b"=> one.txt One\n=> two.txt Two\n=> ../ Back to the city\n",
            "stories/two.txt": b"It was a dark night.\n"}.get(path, b"not found\n"))
        self.player.run(f'N.open(p, "{base}/")')
        self.expect_address(base + "/")
        self.player.click_link(1)
        self.expect_address(base + "/stories/")
        self.assertEqual(self.player.get(STANDS_AS % "places"), "3")
        self.player.click_link(2)
        self.player.expect_window("dark night")
        self.assertEqual(self.address(), base + "/stories/", "a text opens in a window, not as a place")
        self.player.send("k 41 27")  # Escape
        self.player.act("back")
        self.assertEqual(self.address(), base + "/")

    def test_gemini_search(self):
        pem = self.rig.dir / "capsule.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
                        "-keyout", pem, "-out", f"{pem}.crt"], check=True, capture_output=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(f"{pem}.crt", pem)

        def answer(url):
            path = url.partition("://")[2].partition("/")[2]
            if path == "find?gopher%20holes":
                return b"20 text/gemini\r\n" + b"".join(b"=> r%d Result %d\n" % (i, i) for i in range(1, 31))
            return {"": b"20 text/gemini\r\n=> find Search\n=> a A\n",
                    "find": b"10 What are you looking for?\r\n"}.get(path, b"51 Nope\r\n")
        base = "gemini://" + self.serve(answer, tls)
        self.player.run(f'N.open(p, "{base}/")')
        self.expect_address(base + "/")
        self.assertEqual(self.player.get(STANDS_AS % "places"), "2")
        self.player.click_link(1)
        self.player.expect_window("What are you looking for?")
        self.player.type_and_enter("gopher holes")
        self.expect_address(base + "/find?gopher%20holes")
        self.assertEqual(self.player.get(STANDS_AS % "spiral"), "30")


if __name__ == "__main__":
    unittest.main()
