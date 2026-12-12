"""Image sniffing, plus a small GIF decoder (Luanti cannot load GIFs)."""
import math
import struct
import sys
import zlib
from array import array

MAX_PIXELS = 16_000_000
# Moving GIFs become one tall texture. Graphics cards have a limit for its height.
MAX_STRIP_HEIGHT, MAX_STRIP_PIXELS = 8192, 4_000_000
SMOOTH_FRAMES = 24
# The rest of a longer one is left out, because unpacking takes about 0.1 s per million pixels.
MAX_FRAMES, MAX_MOVING_PIXELS = 1000, 40_000_000


class ImageError(ValueError):
    pass


class UnknownFormat(ImageError):
    pass


def prepare(data):
    """Return (data, extension, width, height, animation) in a format Luanti can load."""
    try:
        return _prepare(data)
    except (IndexError, struct.error) as e:
        raise ImageError("The image is damaged") from e


def _prepare(data):
    animation = {}
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        ext, (w, h) = "png", struct.unpack(">II", data[16:24])
    elif data[:2] == b"\xff\xd8":
        ext, (w, h) = "jpg", jpeg_size(data)
    elif data[:6] in (b"GIF87a", b"GIF89a"):
        ext, (data, w, h, animation) = "png", animate(data)
    else:
        raise UnknownFormat("This image format is not supported")
    if not 0 < w * h <= MAX_PIXELS:
        raise ImageError("The image is too large to show")
    return data, ext, w, h, animation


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


def encode_png(w, h, rgba, level=6):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, level)) + chunk(b"IEND", b""))


class Frame:
    """One picture of a GIF, still compressed."""

    def __init__(self, data, pos, palette, control):
        self.left, self.top, self.w, self.h = struct.unpack("<HHHH", data[pos:pos + 8])
        flags = data[pos + 8]
        pos += 9
        self.interlaced = flags & 0x40
        self.transparent = control[3] if control[0] & 1 else None
        self.disposal = control[0] >> 2 & 7
        delay = control[1] | control[2] << 8
        self.delay = 10 * delay if delay > 1 else 100  # as browsers do
        if flags & 0x80:
            size = 3 * (2 << (flags & 7))
            palette, pos = data[pos:pos + size], pos + size
        self.palette = palette
        self.code_size = data[pos]
        pos += 1
        self.body = bytearray()
        while pos < len(data) and data[pos]:
            self.body += data[pos + 1:pos + 1 + data[pos]]
            pos += data[pos] + 1
        self.end = pos + 1

    def draw(self, canvas, width, height):
        """Draw on canvas, an array of RGBA pixels."""
        w = self.w
        pixels = lzw(self.body, self.code_size, w * self.h)
        order = range(self.h)
        if self.interlaced:
            order = [*range(0, self.h, 8), *range(4, self.h, 8), *range(2, self.h, 4), *range(1, self.h, 2)]
        colours = [int.from_bytes(self.palette[i:i + 3] + b"\xff", sys.byteorder)
                   for i in range(0, len(self.palette) - 2, 3)]
        colours += [int.from_bytes(b"\0\0\0\xff", sys.byteorder)] * (256 - len(colours))
        visible = max(0, width - self.left)
        for row, y in enumerate(order):
            line = pixels[row * w:(row + 1) * w][:visible]
            if self.top + y >= height or not line:
                continue
            start = (self.top + y) * width + self.left
            if self.transparent is not None and self.transparent in line:
                below = canvas[start:start + len(line)]
                new = [old if p == self.transparent else colours[p] for p, old in zip(line, below)]
            else:
                new = [colours[p] for p in line]
            canvas[start:start + len(line)] = array("I", new)

    def clear(self, canvas, width, height):
        count = min(self.w, width - self.left)
        if count > 0:
            for y in range(self.top, min(self.top + self.h, height)):
                canvas[y * width + self.left:y * width + self.left + count] = array("I", bytes(4 * count))


def read_gif(data):
    """Return width, height and the frames. Damage after the first frame only ends the list."""
    width, height, flags = data[6] | data[7] << 8, data[8] | data[9] << 8, data[10]
    if not 0 < width * height <= MAX_PIXELS:
        raise ImageError("The image is too large to show")
    pos, palette, control, frames, pixels = 13, b"", bytes(4), [], 0
    if flags & 0x80:
        size = 3 * (2 << (flags & 7))
        palette, pos = data[pos:pos + size], pos + size
    try:
        while True:
            block = data[pos]
            pos += 1
            if block == 0x21:
                if data[pos] == 0xF9:
                    control = data[pos + 2:pos + 6]
                pos += 1
                while data[pos]:
                    pos += data[pos] + 1
                pos += 1
            elif block == 0x2C:
                frame = Frame(data, pos, palette, control)
                pos, control = frame.end, bytes(4)
                if not frames and frame.w * frame.h > MAX_PIXELS:
                    raise ImageError("The image is too large to show")
                # Disposal 3 copies the whole canvas.
                pixels += frame.w * frame.h + (width * height if frame.disposal == 3 else 0)
                if frames and (pixels > MAX_MOVING_PIXELS or len(frames) == MAX_FRAMES):
                    break
                frames.append(frame)
            else:
                break
    except (IndexError, struct.error):
        if not frames:
            raise
    if not frames:
        raise ImageError("The GIF contains no image")
    return width, height, frames


def canvases(width, height, frames):
    """Draw one frame after the other; yields the same array again and again."""
    canvas = array("I", bytes(4 * width * height))
    for i, frame in enumerate(frames):
        before = canvas[:] if frame.disposal == 3 else None
        try:
            frame.draw(canvas, width, height)
        except ImageError:
            if i == 0:
                raise
        yield canvas
        if before:
            canvas[:] = before
        elif frame.disposal == 2:
            frame.clear(canvas, width, height)


def decode_gif(data):
    """Decode the first frame to RGBA."""
    width, height, frames = read_gif(data)
    return width, height, next(canvases(width, height, frames)).tobytes()


def plan_strip(width, height, frames):
    """How to fit an animation into one texture: returns (shrink, count)."""
    total = sum(f.delay for f in frames)
    wanted = math.ceil(total / min(f.delay for f in frames))
    shrink = 1
    while True:
        w, h = math.ceil(width / shrink), math.ceil(height / shrink)
        count = min(MAX_STRIP_HEIGHT // h, MAX_STRIP_PIXELS // (w * h))
        # Rather a little coarser than jerky, but still recognizable.
        if count >= min(wanted, SMOOTH_FRAMES) or height // (shrink + 1) < 100 and count > 1:
            return shrink, min(wanted, count)
        shrink += 1


def animate(data):
    """GIF -> (PNG, width, height, animation). The PNG has the frames below each
    other, all shown equally long, which is what Luanti can play; animation tells
    their number and time in ms. It is empty if nothing moves."""
    width, height, frames = read_gif(data)
    if len(frames) == 1:
        return encode_png(*decode_gif(data)), width, height, {}
    shrink, count = plan_strip(width, height, frames)
    total = sum(f.delay for f in frames)
    out, taken, end = bytearray(), 0, 0
    for frame, canvas in zip(frames, canvases(width, height, frames)):
        end += frame.delay
        picture = None
        while taken < count and total * taken // count < end:
            if picture is None:
                picture = b"".join(canvas[y * width:(y + 1) * width:shrink].tobytes()
                                   for y in range(0, height, shrink))
            out += picture
            taken += 1
    strip = encode_png(math.ceil(width / shrink), math.ceil(height / shrink) * count, bytes(out), 3)
    return strip, width, height, {"frames": count, "frame_time": max(1, round(total / count))}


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
