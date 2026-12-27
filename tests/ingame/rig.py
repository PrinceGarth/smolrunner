"""Runs a real Luanti server and real clients without a screen, for tests.

Uses the engine inside the Luanti Flatpak directly (Flatpak itself cannot run
in every test environment), software rendering, and a small preloaded library
(input_shim.c, needs gcc) that feeds key presses and mouse clicks to a client.
"""
import glob
import http.server
import os
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLATPAK = Path.home() / ".local/share/flatpak"
LIB = "lib/x86_64-linux-gnu"

# Runs Lua that the test writes to cmd.lua, and creates the test accounts.
TEST_MOD = """
local path = core.get_worldpath()
core.register_on_mods_loaded(function()
	core.after(0, function()
		for _, name in ipairs({"alice", "bob"}) do
			core.set_player_password(name, core.get_password_hash(name, ""))
		end
	end)
end)
rawset(_G, "N", smolrunner.nav)
rawset(_G, "PL", core.get_player_by_name)
-- The window each player was shown last.
rawset(_G, "FORM", {})
local show_formspec = core.show_formspec
core.show_formspec = function(name, formname, form)
	FORM[name] = form
	return show_formspec(name, formname, form)
end
-- As if the player had clicked something in the open window.
rawset(_G, "FIELDS", function(name, fields)
	for _, handler in ipairs(core.registered_on_player_receive_fields) do
		if handler(PL(name), "smolrunner:form", fields) then return end
	end
end)
rawset(_G, "WALK", function(name, side, left)
	local player = PL(name)
	if player and left > 0 then
		player:set_pos(vector.offset(player:get_pos(), 0, 0, side * 0.8))
		core.after(0, WALK, name, side, left - 1)
	end
end)
core.register_globalstep(function()
	local file = io.open(path .. "/cmd.lua", "r")
	if not file then return end
	local code = file:read("*a")
	file:close()
	os.remove(path .. "/cmd.lua")
	local ok, result = pcall(assert(loadstring(code)))
	core.safe_file_write(path .. "/out", (ok and "" or "ERROR ") .. tostring(result))
end)
"""


def newest(pattern):
    found = sorted(glob.glob(str(FLATPAK / pattern)))
    if not found:
        raise FileNotFoundError(f"not installed: {pattern}")
    return Path(found[-1])


def serve(answer, tls=None):
    """Serve answer(request line) -> bytes on a free port; returns the server."""
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(answer(self.rfile.readline().strip().decode()))

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

        def finish_request(self, request, address):
            if tls:
                with tls.wrap_socket(request, server_side=True) as request:
                    super().finish_request(request, address)
            else:
                super().finish_request(request, address)

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def serve_http(pages):
    """Serve {path: (status, headers, body)} on a free port; returns the server."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            status, headers, body = pages.get(self.path, (404, {}, b"<p>Not here"))
            self.send_response(status)
            for name, value in {"Content-Type": "text/html", "Content-Length": str(len(body)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        do_HEAD = do_GET

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class FakeGopher(socketserver.ThreadingTCPServer):
    """Every address is a menu with six links to deeper addresses."""
    daemon_threads = True

    def __init__(self):
        class Handler(socketserver.StreamRequestHandler):
            def handle(handler):
                path = handler.rfile.readline().strip().decode() or "/"
                port = handler.server.server_address[1]
                handler.wfile.write("".join(
                    f"1Entry {i}\t{path}{i}\t127.0.0.1\t{port}\r\n" for i in range(1, 7)).encode())
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"gopher://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Rig:
    games = None  # a folder with the game in "smolrunner"; default: as if this repository were cloned into one

    def __init__(self, port=31234):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir, self.port, self.processes = Path(self.tmp.name), port, []
        app = newest("app/org.luanti.luanti/current/active/files")
        runtime = newest("runtime/org.freedesktop.Platform/x86_64/*/active/files")
        branch = runtime.parent.parent.name
        self.gl = newest(f"runtime/org.freedesktop.Platform.GL.default/x86_64/{branch}*/active/files")
        (self.dir / "bin").mkdir()
        (self.dir / "share").mkdir()
        loader = self.dir / "bin/ld-linux-x86-64.so.2"
        loader.write_bytes((runtime / LIB / loader.name).read_bytes())
        loader.chmod(0o755)
        (self.dir / "share/luanti").symlink_to(app / "share/luanti")
        self.shim = self.dir / "shim.so"
        subprocess.run(["gcc", "-shared", "-fPIC", "-o", self.shim, Path(__file__).with_name("input_shim.c"), "-ldl"],
                       check=True)
        self.engine = self.dir / "luanti"
        self.engine.write_text(
            f'#!/bin/sh\nexport LUANTI_USER_PATH="{self.dir}/user" XDG_CACHE_HOME="{self.dir}/cache" '
            f'GCONV_PATH="{runtime / LIB}/gconv"\n[ -n "$SHIM" ] && preload="--preload $SHIM"\n'
            f'exec "{loader}" $preload --library-path "{runtime / LIB}:{app}/lib:$EXTRA_LIBS" '
            f'"{app}/bin/luanti.bin" "$@"\n')
        self.engine.chmod(0o755)
        (self.dir / "user").mkdir()
        (self.dir / "cache").mkdir()
        if not self.games:
            self.games = self.dir / "games"
            self.games.mkdir()
            (self.games / "smolrunner").symlink_to(ROOT)

    def start(self, command, log, **kwargs):
        with open(self.dir / log, "w") as f:
            process = subprocess.Popen(command, stdout=f, stderr=f, start_new_session=True, **kwargs)
        self.processes.append(process)
        return process

    def start_server(self, helper=True, http=True, backend="dummy", settings=""):
        """Start through the launcher, or as a plain Luanti game without the helper.

        backend: where the map is kept; Luanti's own menu makes worlds with sqlite3.
        settings: further lines for the configuration of a server without the helper."""
        self.world = self.dir / "data/world"
        mod = self.world / "worldmods/smoltest"
        mod.mkdir(parents=True)
        (mod / "mod.conf").write_text("name = smoltest\ndepends = smolrunner\n")
        (mod / "init.lua").write_text(TEST_MOD)
        if helper:
            # As if an older version were installed; the launcher must not start that.
            decoy = self.dir / "user/games/smolrunner"
            (decoy / "mods/smolrunner").mkdir(parents=True)
            (decoy / "game.conf").write_text("title = Decoy\n")
            (decoy / "mods/smolrunner/mod.conf").write_text("name = smolrunner\n")
            (decoy / "mods/smolrunner/init.lua").write_text('error("decoy")\n')
            command, env = [sys.executable, str(ROOT / "smolrunner"), "--server", "--port", str(self.port),
                            "--allow-private", "--no-helper-sandbox", "--engine", str(self.engine),
                            "--data", str(self.dir / "data")], {}
        else:
            (self.world / "world.mt").write_text("gameid = smolrunner\nworld_name = world\n"
                                                 f"backend = {backend}\n")
            conf = self.dir / "data/luanti.conf"
            conf.write_text("smolrunner_web_without_helper = true\n"
                            + ("secure.http_mods = smolrunner\n" if http else "")
                            + settings)
            command = [str(self.engine), "--server", "--port", str(self.port), "--config", str(conf),
                       "--world", str(self.world), "--gameid", "smolrunner"]
            env = {"LUANTI_GAME_PATH": str(self.games), "no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}
        self.run_server = lambda: self.start(command, "server.log", env={**os.environ, **env})
        self.server = self.run_server()
        assert self.lua("return 'ready'") == "ready"

    def restart_server(self):
        self.stop_server()
        self.run_again()

    def stop_server(self):
        os.killpg(self.server.pid, signal.SIGTERM)
        self.server.wait(20)

    def run_again(self):
        self.server = self.run_server()
        assert self.lua("return 'ready'") == "ready"

    def lua(self, code, timeout=30):
        """Run code on the server; returns tostring() of its result."""
        out = self.world / "out"
        out.unlink(missing_ok=True)
        (self.world / "cmd.tmp").write_text(code)
        (self.world / "cmd.tmp").rename(self.world / "cmd.lua")
        self.wait_for(out.exists, timeout, "the server to answer")
        result = out.read_text()
        assert not result.startswith("ERROR"), result
        return result

    def wait_for(self, condition, timeout, what):
        end = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > end:
                raise TimeoutError(f"waited {timeout} s for {what}\n" + self.log_tail())
            time.sleep(0.1)

    def log_tail(self):
        return "\n".join((self.dir / "server.log").read_text().splitlines()[-15:])

    def stop(self):
        for process in reversed(self.processes):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
            # The launcher ends before the engine it started, which still has the port.
            end = time.monotonic() + 10
            try:
                while True:
                    os.killpg(process.pid, 0 if time.monotonic() < end else signal.SIGKILL)
                    time.sleep(0.1)
            except ProcessLookupError:
                pass
        self.tmp.cleanup()


class Client:
    def __init__(self, rig, name, settings=""):
        self.rig, self.name, self.dir = rig, name, rig.dir / name
        self.dir.mkdir()
        conf = self.dir / "luanti.conf"
        conf.write_text("screen_w = 640\nscreen_h = 360\nenable_sound = false\nfps_max = 20\nfps_max_unfocused = 20\n"
                        "pause_on_lost_focus = false\nviewing_range = 100\n" + settings)
        gl = rig.gl
        self.process = rig.start(
            [str(rig.engine), "--config", str(conf), "--go", "--address", "127.0.0.1", "--port", str(rig.port),
             "--name", name], f"{name}.log",
            env={**os.environ, "EXTRA_LIBS": f"{gl}/lib", "SDL_VIDEODRIVER": "offscreen", "SDL_AUDIODRIVER": "dummy",
                 "LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "llvmpipe", "LIBGL_DRIVERS_PATH": f"{gl}/lib/dri",
                 "__EGL_VENDOR_LIBRARY_FILENAMES": f"{gl}/share/glvnd/egl_vendor.d/50_mesa.json",
                 "SHIM": str(rig.shim), "SHIM_CMDS": str(self.dir / "events")})
        rig.wait_for(lambda: self.get("s.place ~= nil") == "true", 60, f"{name} to join")
        time.sleep(3)  # until the client has drawn the place

    def get(self, expression):
        """Evaluate Lua with p (player), s (navigation state) and place."""
        return self.rig.lua(f'local p = PL("{self.name}") local s = p and N.state(p) if not s then return "gone" end '
                            f'local place = s.place return tostring({expression})')

    def run(self, code):
        self.rig.lua(f'local p = PL("{self.name}") local s = N.state(p) local center = s.place.plot.center {code}')

    @property
    def path(self):
        return self.get('s.history[s.index].url:gsub("^gopher://[^/]*", "")').split("\t")[0]

    @property
    def cell(self):
        return self.get('place.plot.column .. "," .. place.plot.row')

    def expect(self, path, timeout=20):
        self.rig.wait_for(lambda: self.path == path, timeout, f"{self.name} to reach {path} (is at {self.path})")
        time.sleep(1)

    def open(self, url, path):
        self.run(f'N.open(p, "{url}{path}")')
        self.expect(path)

    def act(self, action):
        self.run(f"N.{action}(p)")
        time.sleep(2)

    def walk(self, side, path):
        """Walk from the rim over the bridge. side: -1 south, 1 north."""
        self.run(f"""p:set_pos(center + vector.new(0, 0, {side} * (s.place.plot.radius + 2)))
            core.after(0.5, WALK, "{self.name}", {side}, 70)""")
        self.expect(path)
        time.sleep(4)

    def click_link(self, number):
        """Aim at a link from the entrance and press the right mouse button."""
        self.run(f"""local at = s.place.places[{number}] p:set_pos(center + smolrunner.scene.ENTRANCE)
            local eye = p:get_pos() eye.y = eye.y + 1.625
            local d = vector.direction(eye, center + vector.new(at.x, (at.ring - 1) * 2 + 1.6, at.z))
            p:set_look_horizontal(core.dir_to_yaw(d)) p:set_look_vertical(-math.asin(d.y))""")
        time.sleep(2)
        self.send("b 3")

    def click_control(self, action):
        """Aim at a control from the entrance and press the right mouse button."""
        self.run(f"""p:set_pos(center + smolrunner.scene.ENTRANCE)
            local eye = p:get_pos() eye.y = eye.y + 1.625
            for _, object in ipairs(s.place.objects) do
                local exhibit = object:get_luaentity().exhibit
                if exhibit and exhibit.action == "{action}" then
                    local d = vector.direction(eye, object:get_pos())
                    p:set_look_horizontal(core.dir_to_yaw(d)) p:set_look_vertical(-math.asin(d.y))
                    return
                end
            end
            error("no such control")""")
        time.sleep(2)
        self.send("b 3")

    def send(self, *events):
        """Feed events to the client; input_shim.c lists them."""
        tmp = self.dir / "events.tmp"
        tmp.write_text("\n".join(events) + "\n")
        tmp.rename(self.dir / "events")

    def screenshot(self, path):
        folder = self.rig.dir / "user/screenshots"
        old = set(folder.glob("*.png"))
        self.send("k 69 1073741893")  # F12
        self.rig.wait_for(lambda: set(folder.glob("*.png")) - old, 20, "a screenshot")
        time.sleep(1)
        (set(folder.glob("*.png")) - old).pop().rename(path)

    def expect_window(self, text):
        self.rig.wait_for(lambda: self.rig.lua(
            f'return (FORM["{self.name}"] or ""):gsub("\\194\\160", " "):find("{text}", 1, true) ~= nil') == "true", 20, f"a window with {text}")
        time.sleep(2)  # until the client has drawn it

    def type_and_enter(self, text):
        self.send(f"t {text}", "k 40 13")

    def leave(self):
        os.killpg(self.process.pid, signal.SIGTERM)
        self.rig.wait_for(lambda: self.get("1") == "gone", 20, f"{self.name} to leave")
