"""Runs the helper as a process of its own; started by the smolrunner launcher.

The token arrives as the first line of stdin, because other programs can see
command lines. The port is announced on stdout. The helper quits when stdin
closes, so it never outlives the launcher.
"""
import argparse
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from smolhelper.fetch import Fetcher  # noqa: E402
from smolhelper.server import HelperServer  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", required=True, help="folder for remembered certificates")
    ap.add_argument("--block-private", action="store_true", help="refuse addresses on the local network")
    args = ap.parse_args()
    token = sys.stdin.readline().strip()
    if not token:
        sys.exit("The helper needs a token on stdin.")
    fetcher = Fetcher(os.path.join(args.state, "known_capsules.json"), allow_private=not args.block_private)
    server = HelperServer(("127.0.0.1", 0), fetcher, token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(server.server_address[1], flush=True)
    sys.stdin.read()


if __name__ == "__main__":
    main()
