"""URL handling for gopher:// and gemini://.

Gopher URLs are parsed by hand: a selector may legally contain '?' or
arbitrary non-UTF-8 bytes, which urllib would split off or mangle.
"""
from dataclasses import dataclass
from urllib.parse import quote, quote_from_bytes, unquote_to_bytes, urljoin, urlsplit, urlunsplit, uses_netloc, uses_relative

for _registry in (uses_netloc, uses_relative):
    _registry.extend(s for s in ("gemini", "nex") if s not in _registry)

SAFE = "/:;=@!$&'()*+,~-._"


class BadURL(ValueError):
    pass


@dataclass
class GopherURL:
    host: str
    port: int = 70
    type: str = "1"
    selector: bytes = b""
    search: bytes | None = None

    def __str__(self):
        host = f"[{self.host}]" if ":" in self.host else self.host
        url = f"gopher://{host}" + (f":{self.port}" if self.port != 70 else "")
        if self.type == "1" and self.selector in (b"", b"/") and self.search is None:
            return url + "/"
        url += f"/{quote(self.type)}{quote_from_bytes(self.selector, SAFE)}"
        if self.search is not None:
            url += "%09" + quote_from_bytes(self.search, "")
        return url


def split_host(netloc, default_port):
    netloc = netloc.rpartition("@")[2]
    try:
        parts = urlsplit("//" + netloc)
        host, port = parts.hostname, parts.port
    except ValueError as e:
        raise BadURL(f"Bad address: {netloc}") from e
    if not host or any(c.isspace() or ord(c) < 32 for c in host):
        raise BadURL("The address has no valid host name")
    return host, port or default_port


def parse_gopher(url):
    # A '#' that belongs to the selector is written %23; after a bare one
    # follows a place in the document, which is not for the server.
    rest = url[len("gopher://"):].partition("#")[0]
    netloc, _, path = rest.partition("/")
    host, port = split_host(netloc, 70)
    if not path:
        return GopherURL(host, port)
    raw = unquote_to_bytes(path)
    gtype, raw = chr(raw[0]), raw[1:]
    selector, tab, search = raw.partition(b"\t")
    # Anything after a line break would be sent as a second request line.
    if any(c in raw for c in b"\r\n\0"):
        raise BadURL("The address contains control characters")
    return GopherURL(host, port, gtype, selector, search if tab else None)


def normalize(url):
    """Turn whatever the user typed into a full URL string."""
    url = url.strip()
    if not url:
        raise BadURL("Empty address")
    if any(ord(c) < 32 for c in url):
        raise BadURL("The address contains control characters")
    if "://" not in url:
        if url.startswith("//"):
            url = url[2:]
        url = "gopher://" + url
    scheme, _, rest = url.partition("://")
    return scheme.lower() + "://" + rest


def normalize_gemini(url):
    p = urlsplit(url)
    host, port = split_host(p.netloc, 1965)
    try:
        ascii_host = host if ":" in host else host.encode("idna").decode()
    except UnicodeError:
        ascii_host = host
    netloc = f"[{ascii_host}]" if ":" in ascii_host else ascii_host
    if port != 1965:
        netloc += f":{port}"
    path = quote(p.path or "/", safe=SAFE + "%")
    query = quote(p.query, safe=SAFE + "%?")
    return urlunsplit(("gemini", netloc, path, query, "")), ascii_host, port


def join(base, link):
    try:
        return urljoin(base, link)
    except ValueError:
        return link


def parent(url):
    """The address one level up, or None at the root of a site."""
    if url.startswith("gopher://"):
        u = parse_gopher(url)
        stripped = u.selector.rstrip(b"/")
        if not stripped and u.type == "1":
            return None
        up = stripped.rpartition(b"/")[0]
        return str(GopherURL(u.host, u.port, "1", up + b"/" if up else b""))
    if url.startswith(("gemini://", "nex://")):
        p = urlsplit(url)
        path = p.path.rstrip("/")
        if not path:
            return None
        return urlunsplit((p.scheme, p.netloc, path.rpartition("/")[0] + "/", "", ""))
    return None
