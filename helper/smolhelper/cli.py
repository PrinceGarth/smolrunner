"""smolrunner-helper: the network helper on its own, for the smolrunner game installed from ContentDB.

It speaks Gopher, Gemini and Nex for the game, which can only make web requests itself.
Run it in a terminal or as a service, then install smolrunner and open a singleplayer world.
"""
import argparse
import os
import secrets
import sys
from pathlib import Path

from .sandbox import start_helper

DEFAULT_PORT = 7071  # the game looks here unless told otherwise


def default_data():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "smolrunner"


def load_token(path, renew=False):
    """The token stays the same between runs, so the game needs to be told only once."""
    if not renew and path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 20:
            return token
    token = secrets.token_urlsafe(24)
    # Owner only; the file is replaced in one step so that nobody sees half a token.
    temporary = path.with_name(path.name + ".new")
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(token + "\n")
    temporary.replace(path)
    return token


def ready_message(port, token, show_token):
    """What to print once the helper runs. The token only goes to a terminal: a service would
    write it into the log, where it stays."""
    lines = [f"Ready! The helper listens on 127.0.0.1:{port}.",
             "Install smolrunner and open a singleplayer world to start browsing.",
             "",
             "The first time, the game has to be told a few things "
             "(details: https://github.com/PrinceGarth/smolrunner/blob/main/docs/README-helper.md):",
             "  - add smolrunner to \"HTTP mods\" (secure.http_mods) in Luanti's settings"]
    if show_token:
        lines += ["  - set \"Helper token\" (smolrunner_token) to:", f"        {token}"]
    else:
        lines += ["  - set \"Helper token\" (smolrunner_token) to the output of: smolrunner-helper --show-token"]
    if port != DEFAULT_PORT:
        lines.append(f"  - set smolrunner_helper_url to http://127.0.0.1:{port}")
    return "\n".join(lines + ["Press Ctrl+C to stop."])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="smolrunner-helper", description=__doc__.strip().split("\n\n")[0])
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="default: %(default)s")
    ap.add_argument("--data", type=Path, default=default_data(), help="where the token and certificates are kept")
    ap.add_argument("--show-token", action="store_true", help="print the token the game needs, and quit")
    ap.add_argument("--new-token", action="store_true", help="replace the token, so that old copies stop working")
    ap.add_argument("--block-private", action="store_true", help="refuse addresses on your local network")
    ap.add_argument("--no-sandbox", action="store_true", help="run with all your permissions (not recommended)")
    args = ap.parse_args(argv)

    data = args.data.expanduser().resolve()
    data.mkdir(parents=True, exist_ok=True)
    data.chmod(0o700)
    token = load_token(data / "token", args.new_token)
    if args.show_token:
        print(token)
        return 0
    state = data / "helper"
    state.mkdir(exist_ok=True)

    process, port = start_helper(state, token, args.block_private, not args.no_sandbox, args.port)
    print(ready_message(port, token, sys.stdout.isatty()), flush=True)
    try:
        return process.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        process.kill()
        process.wait()
        process.stdout.close()
        process.stdin.close()
