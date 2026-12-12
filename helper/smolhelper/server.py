"""Tiny HTTP API on localhost that the game mod talks to.

GET /page?url=...[&q=search text][&accept=certificate fingerprint][&guess=1] -> JSON
GET /web?url=...   -> the same for web pages, but text as {url, type, text}
GET /blob?id=...  -> image bytes announced by an earlier /page answer
Every request needs the X-Smolrunner-Token header, so that web pages and other
programs on this machine cannot use the helper as a proxy.
"""
import hmac
import json
import secrets
import threading
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

MAX_BLOBS = 16


class HelperServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, fetcher, token):
        super().__init__(address, Handler)
        self.fetcher, self.token = fetcher, token
        self.blobs, self.lock = OrderedDict(), threading.Lock()

    def keep_blob(self, data):
        key = secrets.token_hex(8)
        with self.lock:
            self.blobs[key] = data
            while len(self.blobs) > MAX_BLOBS:
                self.blobs.popitem(last=False)
        return key


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        token = self.headers.get("X-Smolrunner-Token", "")
        if not hmac.compare_digest(token.encode(), self.server.token.encode()):
            return self.reply(403, b"bad token", "text/plain")
        parts = urlsplit(self.path)
        args = {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        if parts.path in ("/page", "/web") and "url" in args:
            try:
                if parts.path == "/web":
                    page, blob = self.server.fetcher.web(args["url"])
                else:
                    page, blob = self.server.fetcher.fetch(args["url"], args.get("q"), args.get("accept"), "guess" in args)
            except Exception as e:  # a bug must reach the player as a message, not a timeout
                page, blob = {"kind": "error", "url": args["url"], "message": f"Internal error: {e!r}"}, None
            if blob is not None:
                page["blob"] = self.server.keep_blob(blob)
            body = json.dumps({k: v for k, v in page.items() if v is not None}).encode()
            return self.reply(200, body, "application/json")
        if parts.path == "/blob":
            with self.server.lock:
                blob = self.server.blobs.get(args.get("id"))
            if blob is not None:
                return self.reply(200, blob, "application/octet-stream")
        self.reply(404, b"not found", "text/plain")
