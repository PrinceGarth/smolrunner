"""HTTP and HTTPS. Pages are passed on as they are; the game has the HTML parser."""
import http.client
import re
import socket
import ssl
import threading
import time
import zlib
from urllib.parse import quote, urlsplit, urlunsplit

from . import parse, urls
from .fetch import MAX_BYTES, MAX_REDIRECTS, TIMEOUT, FetchError

PORTS = {"http": 80, "https": 443}
TOO_LARGE = f"The file is larger than {MAX_BYTES // 1024 // 1024} MB"
TOO_SLOW = "The server took too long to answer"
UTF16 = (b"\xff\xfe", b"\xfe\xff")
MULTIBYTE = re.compile(rb"[\xc2-\xf4][\x80-\xbf]")
META_CHARSET = re.compile(rb"<meta[^>]{0,500}?charset\s*=\s*[\"']?\s*([\w:.-]+)", re.IGNORECASE)
# Browsers read these as Windows-1252, because that is what they usually are.
LATIN = {"iso-8859-1", "iso8859-1", "latin1", "latin-1", "us-ascii", "ascii"}
TEXT_TYPES = {"application/json", "application/xml", "application/javascript", "application/rss+xml",
              "application/atom+xml"}


def split(url):
    """Return (address in its canonical form, scheme, host, port, request target)."""
    p = urlsplit(url)
    scheme = p.scheme.lower()
    host, port = urls.split_host(p.netloc, PORTS[scheme])
    try:
        if ":" not in host:
            # Links arrive with every foreign letter percent-encoded.
            host = urls.unquote_to_bytes(host).decode("utf-8").encode("idna").decode()
            if re.search(r"[^\w.-]", host, re.ASCII):
                raise UnicodeError("characters that a host name cannot have")
    except UnicodeError as e:
        raise urls.BadURL(f"Bad address: {host}") from e
    netloc = f"[{host}]" if ":" in host else host
    if port != PORTS[scheme]:
        netloc += f":{port}"
    path = quote(p.path or "/", safe=urls.SAFE + "%")
    query = quote(p.query, safe=urls.SAFE + "%?")
    target = path + (f"?{query}" if query else "")
    return urlunsplit((scheme, netloc, path, query, "")), scheme, host, port, target


def decode(data, charset):
    if data.startswith(b"\xef\xbb\xbf"):
        charset, data = "utf-8", data[3:]
    elif data.startswith(UTF16):
        charset = "utf-16"
    found = META_CHARSET.search(data[:4096])
    said = found[1].decode().lower() if found else ""
    charset = (charset or said).strip().lower()
    if charset in ("utf-8", "utf8") and not MULTIBYTE.search(data) and not data.isascii():
        # It says UTF-8, but has never been.
        charset = said if said not in ("", "utf-8", "utf8") else "cp1252"
    if charset in LATIN:
        charset = "cp1252"
    try:
        text = data.decode(charset, "replace") if charset else parse.decode(data)
    except (LookupError, ValueError):
        text = parse.decode(data)
    return text.encode("utf-8", "replace").decode("utf-8")


def unpack(data, encoding):
    """Some servers compress although they were asked not to."""
    encoding = encoding.strip().lower()
    if encoding in ("br", "zstd", "compress", "x-compress"):
        raise FetchError("The server sent the page in a form that cannot be read")
    if encoding not in ("gzip", "x-gzip", "deflate"):
        return data  # anything else is a mistake, such as the character set
    for bits in (47, -15):  # gzip or zlib, or else deflate without any header
        try:
            data = zlib.decompressobj(bits).decompress(data, MAX_BYTES + 1)
        except zlib.error:
            continue
        if len(data) > MAX_BYTES:
            raise FetchError(TOO_LARGE)
        return data
    raise FetchError("The page arrived damaged")


def kind_of(headers):
    """html, text, image, other, or None if the server does not say."""
    if not headers.get("Content-Type"):
        return None
    kind = headers.get_content_type()
    if kind in ("text/html", "application/xhtml+xml"):
        return "html"
    if kind.startswith("image/") and kind != "image/svg+xml":
        return "image"
    return "text" if kind.startswith("text/") or kind in TEXT_TYPES else "other"


def shut(sock):
    try:
        # Not the method of TLS sockets, which would turn off the encryption first.
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass


def request(fetcher, scheme, host, port, target, deadline):
    """Return (status, reason, headers, body) of one request. body is empty if there is no use for it."""
    connection = http.client.HTTPConnection(host, port)
    connection.default_port = PORTS[scheme]
    # http.client forgets the socket once the headers are there, so it is kept here.
    sock, response = fetcher.connect(host, port, deadline), None
    if scheme == "https":
        sock = fetcher.web_tls.wrap_socket(sock, server_hostname=host, do_handshake_on_connect=False)
    connection.sock = sock
    # A server that sends a byte now and then would never hit a socket timeout.
    timer = threading.Timer(max(0, deadline - time.monotonic()), shut, [sock])
    timer.daemon = True
    timer.start()
    try:
        if scheme == "https":
            sock.do_handshake()
        connection.request("GET", target, headers={
            "User-Agent": "smolrunner", "Accept": "text/html, text/*;q=0.9, image/*;q=0.8, */*;q=0.1",
            "Accept-Encoding": "identity", "Connection": "close"})
        response = connection.getresponse()
        body = b""
        if response.status < 300 and kind_of(response.headers) != "other":
            try:
                body = response.read(MAX_BYTES + 1)
            except http.client.IncompleteRead as e:
                body = e.partial
        if time.monotonic() >= deadline:
            raise FetchError(TOO_SLOW)
        return response.status, response.reason, response.headers, body
    except ssl.SSLCertVerificationError as e:
        raise FetchError(f"The certificate of {host} is not valid, so the connection is not safe. ({e.verify_message})",
                         answered=True) from e
    except (OSError, http.client.HTTPException) as e:
        if isinstance(e, TimeoutError) or time.monotonic() >= deadline:
            raise FetchError(TOO_SLOW) from e
        if isinstance(e, OSError):
            raise
        raise FetchError("The server sent an invalid answer") from e
    finally:
        timer.cancel()
        if response:
            response.close()
        connection.close()
        sock.close()


def open_page(fetcher, url):
    """Return (page, blob): {url, type, text}, or a finished page."""
    deadline = time.monotonic() + TIMEOUT
    for _ in range(MAX_REDIRECTS + 1):
        url, *where = split(url)
        status, reason, headers, body = request(fetcher, *where, deadline)
        location = headers.get("Location")
        if status not in (301, 302, 303, 307, 308) or not location:
            break
        # Header lines arrive as Latin-1, but modern servers mean UTF-8.
        old, url = url, urls.join(url, location.strip().encode("latin-1", "replace").decode("utf-8", "replace"))
        if urlsplit(url).scheme.lower() not in PORTS:
            return {"kind": "page", "format": "text", "url": old, "title": "This page has moved",
                    "lines": [{"t": "link", "s": url, "url": url, "icon": parse.icon_for_url(url)}]}, None
    else:
        raise FetchError("The page forwards too many times", answered=True)
    if status >= 400:
        raise FetchError(f"The server answered: {status} {parse.clean(reason)}", answered=True)
    title = parse.decode(urls.unquote_to_bytes(urlsplit(url).path)).strip("/").rpartition("/")[2] or urlsplit(url).hostname
    kind = kind_of(headers)
    if kind is None:
        start = body[:4096].lstrip()
        if body.startswith(UTF16):
            start = body[2:4096].replace(b"\0", b"").lstrip()
        kind = "other" if b"\0" in start else "html" if start[:1] == b"<" else "text"
    if kind == "other":
        name = headers.get_content_type() if headers.get("Content-Type") else "application/octet-stream"
        return {"kind": "external", "url": url, "title": f"{title} ({name})"}, None
    if len(body) > MAX_BYTES:
        raise FetchError(TOO_LARGE)
    body = unpack(body, headers.get("Content-Encoding", ""))
    if kind == "image":
        return fetcher.image_page(url, title, body)
    return {"url": url, "type": "text/html" if kind == "html" else "text/plain", "text": decode(body, headers.get_content_charset())}, None
