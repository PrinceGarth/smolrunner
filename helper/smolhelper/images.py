"""Image sniffing, plus a small GIF decoder (Luanti cannot load GIFs)."""
import struct
import zlib

MAX_PIXELS = 16_000_000


class ImageError(ValueError):
    pass


def prepare(data):
    """Return (data, extension, width, height) in a format Luanti can load."""
    try:
        return _prepare(data)
    except (IndexError, struct.error) as e:
        raise ImageError("The image is damaged") from e


def _prepare(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        ext, (w, h) = "png", struct.unpack(">II", data[16:24])
    elif data[:2] == b"\xff\xd8":
        ext, (w, h) = "jpg", jpeg_size(data)
    elif data[:6] in (b"GIF87a", b"GIF89a"):
        w, h, rgba = decode_gif(data)
        data, ext = encode_png(w, h, rgba), "png"
    else:
        raise ImageError("This image format is not supported")
    if not 0 < w * h <= MAX_PIXELS:
        raise ImageError("The image is too large to show")
    return data, ext, w, h


def jpeg_size(data):
    i = 2
    while i + 9 <= len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        if marker == 0xFF:
            i += 1
        elif marker == 1 or 0xD0 <= marker <= 0xD9:
            i += 2
        else:
            i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    raise ImageError("Damaged JPEG image")


def encode_png(w, h, rgba):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def decode_gif(data):
    """Decode the first frame to RGBA."""
    width, height, flags = data[6] | data[7] << 8, data[8] | data[9] << 8, data[10]
    if not 0 < width * height <= MAX_PIXELS:
        raise ImageError("The image is too large to show")
    pos, palette, transparent = 13, b"", None
    if flags & 0x80:
        size = 3 * (2 << (flags & 7))
        palette, pos = data[pos:pos + size], pos + size
    while True:
        block = data[pos]
        pos += 1
        if block == 0x21:
            if data[pos] == 0xF9 and data[pos + 2] & 1:
                transparent = data[pos + 5]
            pos += 1
            while data[pos]:
                pos += data[pos] + 1
            pos += 1
        elif block == 0x2C:
            break
        else:
            raise ImageError("The GIF contains no image")
    left, top, w, h = struct.unpack("<HHHH", data[pos:pos + 8])
    flags = data[pos + 8]
    pos += 9
    if w * h > MAX_PIXELS:
        raise ImageError("The image is too large to show")
    if flags & 0x80:
        size = 3 * (2 << (flags & 7))
        palette, pos = data[pos:pos + size], pos + size
    code_size = data[pos]
    pos += 1
    body = bytearray()
    while pos < len(data) and data[pos]:
        body += data[pos + 1:pos + 1 + data[pos]]
        pos += data[pos] + 1
    pixels = lzw(body, code_size, w * h)

    order = range(h)
    if flags & 0x40:
        order = [*range(0, h, 8), *range(4, h, 8), *range(2, h, 4), *range(1, h, 2)]
    colours = [palette[i:i + 3] + b"\xff" for i in range(0, len(palette) - 2, 3)]
    colours += [b"\0\0\0\xff"] * (256 - len(colours))
    if transparent is not None:
        colours[transparent] = b"\0\0\0\0"
    out = bytearray(width * height * 4)
    for row, y in enumerate(order):
        if top + y >= height:
            continue
        line = pixels[row * w:(row + 1) * w][:max(0, width - left)]
        start = ((top + y) * width + left) * 4
        out[start:start + len(line) * 4] = b"".join(colours[p] for p in line)
    return width, height, bytes(out)


def lzw(body, code_size, limit):
    if not 1 <= code_size <= 8:
        raise ImageError("Damaged GIF image")
    clear, end = 1 << code_size, (1 << code_size) + 1
    base = [bytes([i]) for i in range(clear)] + [b"", b""]
    table, width, prev = list(base), code_size + 1, None
    out, acc, bits = bytearray(), 0, 0
    for byte in body:
        acc |= byte << bits
        bits += 8
        while bits >= width:
            code = acc & ((1 << width) - 1)
            acc >>= width
            bits -= width
            if code == clear:
                table, width, prev = list(base), code_size + 1, None
                continue
            if code == end or len(out) >= limit:
                return bytes(out[:limit])
            if code < len(table):
                entry = table[code]
            elif prev is not None and code == len(table):
                entry = prev + prev[:1]
            else:
                raise ImageError("Damaged GIF image")
            out += entry
            if prev is not None and len(table) < 4096:
                table.append(prev + entry[:1])
                if len(table) == 1 << width and width < 12:
                    width += 1
            prev = entry
    return bytes(out[:limit])
