"""Turn raw protocol responses into one simple line-based page format.

A line is {"t": kind, "s": text}, where kind is text, pre, h1, h2, h3, quote,
list or link. Links also carry "url" and "icon" (which 3D object to show).
"""
import re
from html.parser import HTMLParser

from . import urls

GOPHER_ICONS = {
    "0": "text", "1": "menu", "2": "telnet", "3": "error", "4": "binary", "5": "binary",
    "6": "binary", "7": "search", "8": "telnet", "9": "binary", "T": "telnet",
    "g": "image", "I": "image", "p": "image", ":": "image",
    "s": "sound", "<": "sound", "h": "web", "d": "binary", "P": "binary", ";": "binary",
    "M": "text", "c": "text", "x": "text",
}
EXTENSIONS = {
    "image": ("png", "jpg", "jpeg", "gif", "webp", "bmp"),
    "sound": ("ogg", "mp3", "wav", "flac", "opus", "mid"),
    "binary": ("zip", "gz", "tar", "pdf", "exe", "iso", "epub", "bin", "7z", "xz"),
    "text": ("txt", "md", "c", "py", "log"),
}


def decode(data, charset=None):
    for enc in (charset, "utf-8"):
        if enc:
            try:
                return data.decode(enc)
            except (UnicodeDecodeError, LookupError):
                pass
    return data.decode("cp1252", "replace")


def clean(text):
    """Expand tabs and drop terminal colour codes and control characters."""
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c == "\x1b":
            i += 1
            if i < len(text) and text[i] == "[":
                i += 1
                while i < len(text) and not "@" <= text[i] <= "~":
                    i += 1
            i += 1
            continue
        if c == "\t" or c >= " " and not "\x7f" <= c <= "\x9f":
            out.append(c)
        i += 1
    return "".join(out).expandtabs(8).rstrip()


def icon_for_url(url):
    scheme = url.partition(":")[0].lower()
    if scheme == "gopher":
        try:
            return GOPHER_ICONS.get(urls.parse_gopher(url).type, "binary")
        except urls.BadURL:
            return "error"
    if scheme in ("gemini", "nex"):
        path = url.partition("?")[0].lower()
        if scheme == "nex" and (path.endswith("/") or path.count("/") == 2):
            return "menu"
        ext = path.rpartition("/")[2].rpartition(".")[2]
        for icon, exts in EXTENSIONS.items():
            if ext in exts:
                return icon
        return "capsule" if scheme == "gemini" else "text"
    return "telnet" if scheme == "telnet" else "web"


def gopher_menu(data):
    lines = []
    for raw in data.split(b"\n"):
        raw = raw.rstrip(b"\r")
        if raw == b".":
            break
        if not raw:
            continue
        gtype = chr(raw[0])
        fields = raw[1:].split(b"\t")
        name = clean(decode(fields[0]))
        if gtype == "i" or len(fields) < 3:
            lines.append({"t": "pre", "s": name if gtype in "i3" else clean(decode(raw))})
            continue
        if gtype == "3":
            lines.append({"t": "pre", "s": "Error: " + name})
            continue
        selector, host = fields[1], decode(fields[2]).strip()
        port = fields[3].strip() if len(fields) > 3 else b""
        port = int(port) if port.isdigit() and 0 < int(port) < 65536 else 70
        if gtype == "h" and selector[:4].upper() == b"URL:":
            url = clean(decode(selector[4:]))
        elif gtype == "h" and selector[:5].upper() == b"/URL:":
            url = clean(decode(selector[5:]))
        elif gtype in "8T":
            url = f"telnet://{host}:{port if fields[3:] else 23}"
        else:
            url = str(urls.GopherURL(host, port, gtype, selector))
        icon = GOPHER_ICONS.get(gtype, "binary")
        if gtype == "h" and not url.startswith("http"):
            icon = "text" if url.startswith("gopher") else icon_for_url(url)
        lines.append({"t": "link", "s": name.strip() or url, "url": url, "icon": icon})
    return lines


def gemtext(text, base):
    lines, pre = [], False
    for raw in text.split("\n"):
        raw = raw.rstrip("\r")
        if raw.startswith("```"):
            pre = not pre
        elif pre:
            lines.append({"t": "pre", "s": clean(raw)})
        elif raw.startswith("=>"):
            parts = raw[2:].split(None, 1)
            if parts:
                url = urls.join(base, parts[0])
                name = clean(parts[1]).strip() if len(parts) > 1 else ""
                lines.append({"t": "link", "s": name or url, "url": url, "icon": icon_for_url(url)})
        elif raw.startswith("#"):
            level = min(len(raw) - len(raw.lstrip("#")), 3)
            lines.append({"t": f"h{level}", "s": clean(raw[level:]).strip()})
        elif raw.startswith("* "):
            lines.append({"t": "list", "s": clean(raw[2:])})
        elif raw.startswith(">"):
            lines.append({"t": "quote", "s": clean(raw[1:]).strip()})
        else:
            lines.append({"t": "text", "s": clean(raw)})
    return lines


def nex_directory(text, base):
    """Plain text in which lines starting with "=> " are links."""
    lines = []
    for line in plain(text):
        parts = line["s"][3:].split(None, 1) if line["s"].startswith("=> ") else None
        if parts:
            url = urls.join(base, parts[0])
            line = {"t": "link", "s": parts[1].strip() if len(parts) > 1 else parts[0], "url": url,
                    "icon": icon_for_url(url)}
        lines.append(line)
    return lines


def plain(text, gopher=False):
    out = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while out and not out[-1].strip():
        out.pop()
    if gopher and out and out[-1] == ".":
        out.pop()
    return [{"t": "pre", "s": clean(line)} for line in out]


class _HTML(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "ul", "ol", "table", "hr"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip, self.pre = [], 0, 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style")
        self.pre += tag == "pre"
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style") and self.skip > 0
        self.pre -= tag == "pre" and self.pre > 0
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data if self.pre else re.sub(r"\s+", " ", data))


def html(text):
    p = _HTML()
    p.feed(text)
    p.close()
    lines = []
    for line in "".join(p.parts).split("\n"):
        line = clean(line)
        if line.strip() or (lines and lines[-1]["s"]):
            lines.append({"t": "text", "s": line})
    return lines
