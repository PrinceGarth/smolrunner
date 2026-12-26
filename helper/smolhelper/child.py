"""Runs the helper as a process of its own; started by sandbox.start_helper.

The token arrives as the first line of stdin, because other programs can see
command lines. The port is announced on stdout. The helper quits when stdin
closes, so it never outlives the program that started it.
"""
import argparse
import os
import sys
import threading

from .fetch import Fetcher
from .server import HelperServer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", required=True, help="folder for remembered certificates")
    ap.add_argument("--block-private", action="store_true", help="refuse addresses on the local network")
    ap.add_argument("--port", type=int, default=0, help="default: any free port")
    args = ap.parse_args()
    token = sys.stdin.readline().strip()
    if not token:
        sys.exit("The helper needs a token on stdin.")
    fetcher = Fetcher(os.path.join(args.state, "known_capsules.json"), allow_private=not args.block_private)
    server = HelperServer(("127.0.0.1", args.port), fetcher, token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(server.server_address[1], flush=True)
    sys.stdin.read()
