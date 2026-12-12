"""Fetch gopher://, gemini:// and nex:// addresses and describe the result."""
import hashlib
import ipaddress
import json
import os
import socket
import ssl
import threading
import time
from urllib.parse import quote, urlsplit, urlunsplit

from . import images, parse, urls

MAX_BYTES = 4 * 1024 * 1024
MAX_LINES = 20000
TIMEOUT = 20
MAX_REDIRECTS = 5


class FetchError(Exception):
    def __init__(self, message, **extra):
        super().__init__(message)
        self.extra = extra


class Fetcher:
    def __init__(self, trust_file=None, allow_private=True):
        self.allow_private = allow_private
        self.trust_file = trust_file
        self.lock = threading.Lock()
        self.trust = {}
        if trust_file and os.path.exists(trust_file):
            with open(trust_file, encoding="utf-8") as f:
                self.trust = json.load(f)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.tls.check_hostname = False
        # Gemini uses self-signed certificates; check_trust() pins them instead.
        self.tls.verify_mode = ssl.CERT_NONE
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
        # The web has certificate authorities, so there everything is checked.
        self.web_tls = ssl.create_default_context()

    # -- network ----------------------------------------------------------

    def connect(self, host, port, deadline, patience=10):
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError) as e:
            raise FetchError(f"Could not find the server {host}") from e
        error = None
        for family, kind, proto, _, addr in infos:
            if not self.allow_private and not ipaddress.ip_address(addr[0].partition("%")[0]).is_global:
                error = "addresses on the local network are blocked"
                continue
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(max(0.1, min(patience, deadline - time.monotonic())))
                sock.connect(addr)
                sock.settimeout(max(0.1, deadline - time.monotonic()))
                return sock
            except OSError as e:
                sock.close()
                error = e.strerror or str(e)
        raise FetchError(f"Could not connect to {host}: {error}")

    @staticmethod
    def read_all(sock, deadline):
        data = bytearray()
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise FetchError("The server took too long to answer")
            sock.settimeout(left)
            try:
                chunk = sock.recv(65536)
            except TimeoutError as e:
                raise FetchError("The server took too long to answer") from e
            except (ConnectionError, ssl.SSLError) as e:
                if data:
                    return bytes(data)
                raise FetchError("The server closed the connection") from e
            if not chunk:
                return bytes(data)
            data += chunk
            if len(data) > MAX_BYTES:
                raise FetchError(f"The file is larger than {MAX_BYTES // 1024 // 1024} MB")

    def check_trust(self, host, port, cert, accept):
        key, seen = f"{host}:{port}", hashlib.sha256(cert).hexdigest()
        with self.lock:
            known = self.trust.get(key)
            if known == seen:
                return
            if known and not accept:
                raise FetchError(
                    f"The certificate of {host} has changed since your last visit. This is normal when a "
                    "capsule renews it, but it could also mean someone is intercepting the connection.",
                    code="cert", fingerprint=seen)
            if known and accept != seen:
                raise FetchError(f"The certificate of {host} changed again. Please retry.", code="cert",
                                 fingerprint=seen)
            self.trust[key] = seen
            if self.trust_file:
                tmp = self.trust_file + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.trust, f, indent=1)
                os.replace(tmp, self.trust_file)

    # -- entry point ------------------------------------------------------

    def fetch(self, url, query=None, accept=None, guess=False):
        """Return (page, blob). blob is image data for pages of kind image.

        guess: nobody said that this is a Gopher server. Many web servers do not
        even refuse, so this is given up sooner."""
        return self.guarded(url, self.open, query, accept, 3 if guess else 10)

    def web(self, url):
        """The same for http:// and https://, but text is returned as {url, type, text}."""
        from . import web
        return self.guarded(url, lambda address: web.open_page(self, address))

    @staticmethod
    def guarded(url, action, *args):
        """Run action(url, ...) and turn its errors into pages."""
        try:
            url = urls.normalize(url)
            return action(url, *args)
        except FetchError as e:
            return {"kind": "error", "url": url, "message": str(e), **e.extra}, None
        except (urls.BadURL, images.ImageError) as e:
            return {"kind": "error", "url": url, "message": str(e)}, None
        except (OSError, ssl.SSLError) as e:
            return {"kind": "error", "url": url, "message": f"Connection failed: {e}"}, None
        except ValueError:  # from urllib, for example for "http://[x/"
            return {"kind": "error", "url": url, "message": f"Bad address: {url}"}, None

    def open(self, url, query, accept, patience):
        scheme = url.partition(":")[0]
        if scheme == "gopher":
            page, blob = self.gopher(url, query, patience)
        elif scheme == "gemini":
            page, blob = self.gemini(url, query, accept)
        elif scheme == "nex":
            page, blob = self.nex(url)
        else:
            return {"kind": "external", "url": url, "title": url}, None
        if len(page.get("lines", ())) > MAX_LINES:
            page["lines"] = page["lines"][:MAX_LINES] + [{"t": "text", "s": "[Page cut off here: too long]"}]
        page["up"] = urls.parent(page["url"])
        return page, blob

    def image_page(self, url, title, data):
        try:
            data, ext, w, h, animation = images.prepare(data)
        except images.UnknownFormat:  # such as WebP
            return {"kind": "external", "url": url, "title": title}, None
        return {"kind": "image", "url": url, "title": title, "ext": ext, "w": w, "h": h, **animation}, data

    # -- gopher -----------------------------------------------------------

    def gopher(self, url, query, patience):
        u = urls.parse_gopher(url)
        if query is not None:
            u.search = query.encode().translate(None, b"\r\n\t\0")
        url = str(u)
        title = parse.decode(u.selector).strip("/").rpartition("/")[2] or u.host
        if u.type == "7" and u.search is None:
            return {"kind": "input", "url": url, "title": title, "prompt": f"Search {u.host}"}, None
        icon = parse.GOPHER_ICONS.get(u.type, "binary")
        if u.type != "h" and icon in ("telnet", "sound", "binary"):
            return {"kind": "external", "url": url, "title": title}, None
        request = u.selector + (b"\t" + u.search if u.search is not None else b"") + b"\r\n"
        deadline = time.monotonic() + TIMEOUT
        with self.connect(u.host, u.port, deadline, patience) as sock:
            sock.sendall(request)
            data = self.read_all(sock, deadline)
        if u.type in "17":
            if u.search:
                title = "Search: " + parse.clean(parse.decode(u.search))
            return {"kind": "page", "format": "menu", "url": url, "title": title,
                    "lines": parse.gopher_menu(data), "search": u.type == "7"}, None
        if icon == "image":
            return self.image_page(url, title, data)
        text = parse.decode(data)
        if u.type == "h":
            return {"kind": "page", "format": "html", "url": url, "title": title, "source": text}, None
        return {"kind": "page", "format": "text", "url": url, "title": title,
                "lines": parse.plain(text, gopher=True)}, None

    # -- nex --------------------------------------------------------------

    def nex(self, url):
        """https://nightfall.city/nex/info/specification.txt"""
        p = urlsplit(url)
        host, port = urls.split_host(p.netloc, 1900)
        path = urls.unquote_to_bytes(p.path or "/")
        if any(c in path for c in b"\r\n\0"):
            raise urls.BadURL("The address contains control characters")
        url = urlunsplit(("nex", p.netloc, p.path or "/", "", ""))
        title = parse.decode(path).strip("/").rpartition("/")[2] or host
        directory = path.endswith(b"/")
        icon = "menu" if directory else parse.icon_for_url(url)
        if icon in ("sound", "binary"):
            return {"kind": "external", "url": url, "title": title}, None
        deadline = time.monotonic() + TIMEOUT
        with self.connect(host, port, deadline) as sock:
            sock.sendall(path.lstrip(b"/") + b"\r\n")
            data = self.read_all(sock, deadline)
        if icon == "image":
            return self.image_page(url, title, data)
        text = parse.decode(data)
        return {"kind": "page", "format": "menu" if directory else "text", "url": url, "title": title,
                "lines": parse.nex_directory(text, url) if directory else parse.plain(text)}, None

    # -- gemini -----------------------------------------------------------

    def gemini(self, url, query, accept):
        if query is not None:
            p = urlsplit(url)
            url = urlunsplit((p.scheme, p.netloc, p.path, quote(query, safe=""), ""))
        for _ in range(MAX_REDIRECTS + 1):
            url, host, port = urls.normalize_gemini(url)
            if len(url.encode()) > 1024:
                raise FetchError("The address is too long for Gemini")
            status, meta, body = self.gemini_request(url, host, port, accept)
            if status[0] != "3":
                return self.gemini_page(url, status, meta, body)
            target = urls.join(url, meta)
            if not target.startswith("gemini://"):
                return {"kind": "page", "format": "gemtext", "url": url, "title": "Redirect", "lines": [
                    {"t": "text", "s": "This page points to another kind of address:"},
                    {"t": "link", "s": target, "url": target, "icon": parse.icon_for_url(target)}]}, None
            url = target
        raise FetchError("The server redirected too many times")

    def gemini_request(self, url, host, port, accept):
        deadline = time.monotonic() + TIMEOUT
        with self.connect(host, port, deadline) as raw:
            raw.settimeout(max(0.1, deadline - time.monotonic()))
            with self.tls.wrap_socket(raw, server_hostname=host) as sock:
                self.check_trust(host, port, sock.getpeercert(binary_form=True), accept)
                sock.sendall(url.encode() + b"\r\n")
                data = self.read_all(sock, deadline)
        header, sep, body = data.partition(b"\n")
        header = header.decode("utf-8", "replace").rstrip("\r")
        status, _, meta = header.partition(" ")
        if not sep or len(status) != 2 or not (status.isascii() and status.isdigit()):
            raise FetchError("The server sent an invalid answer")
        return status, parse.clean(meta).strip(), body

    def gemini_page(self, url, status, meta, body):
        host = urlsplit(url).hostname
        if status[0] == "1":
            return {"kind": "input", "url": url, "title": host, "prompt": meta or "Input",
                    "secret": status == "11"}, None
        if status[0] == "6":
            raise FetchError(f"This page needs a client certificate, which is not supported. ({meta or status})")
        if status[0] != "2":
            raise FetchError(f"The server answered: {meta or 'error'} ({status})")
        mime, *params = [p.strip() for p in (meta or "text/gemini").split(";")]
        mime = mime.lower()
        charset = next((p.partition("=")[2].strip('"') for p in params if p.lower().startswith("charset=")), None)
        title = parse.decode(urls.unquote_to_bytes(urlsplit(url).path)).strip("/").rpartition("/")[2] or host
        if mime == "text/gemini":
            lines = parse.gemtext(parse.decode(body, charset), url)
            title = next((l["s"] for l in lines if l["t"] == "h1" and l["s"]), title)
            return {"kind": "page", "format": "gemtext", "url": url, "title": title, "lines": lines,
                    "search": bool(urlsplit(url).query)}, None
        if mime == "text/html":
            return {"kind": "page", "format": "html", "url": url, "title": title,
                    "source": parse.decode(body, charset)}, None
        if mime.startswith("text/"):
            return {"kind": "page", "format": "text", "url": url, "title": title,
                    "lines": parse.plain(parse.decode(body, charset))}, None
        if mime.startswith("image/"):
            return self.image_page(url, title, body)
        return {"kind": "external", "url": url, "title": f"{title} ({mime})"}, None
