#!/usr/bin/env python3
"""Regenerate every texture of the game (needs Pillow; only for developers).

Usage: make_textures.py path/to/Cousine-Bold.ttf
Cousine (Apache License 2.0) ships with Luanti in share/luanti/fonts.
"""
import sys
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).parent.parent / "mods/smolrunner/textures"
GLYPH_W, GLYPH_H = 12, 22

ICONS = {}


def icon(fn):
    ICONS[fn.__name__] = fn
    return fn


@icon
def menu(d):
    d.rectangle((1, 3, 6, 5), "#d99a26")
    d.rectangle((1, 5, 14, 13), "#f2b63c")
    d.rectangle((1, 7, 14, 7), "#ffd878")
    d.rectangle((1, 13, 14, 13), "#b87a18")


@icon
def text(d):
    d.rectangle((3, 1, 12, 14), "#f4f1e6")
    d.rectangle((10, 1, 12, 3), "#c9c4b0")
    for y in (4, 6, 8, 10, 12):
        d.line((5, y, 10 if y != 12 else 8, y), "#4a5a78")


@icon
def search(d):
    d.ellipse((1, 1, 10, 10), "#3a4a60")
    d.ellipse((3, 3, 8, 8), "#9fe0ff")
    d.line((4, 4, 5, 4), "#ffffff")
    d.line((10, 10, 14, 14), "#d0702c", 3)


@icon
def image(d):
    d.rectangle((0, 2, 15, 13), "#9a6434")
    d.rectangle((2, 4, 13, 11), "#86cdf2")
    d.polygon([(2, 11), (6, 6), (10, 11)], "#3f9c52")
    d.polygon([(8, 11), (11, 8), (13, 11)], "#2d7a3e")
    d.rectangle((10, 5, 11, 6), "#ffe46b")


@icon
def sound(d):
    d.rectangle((5, 2, 13, 4), "#c77dff")
    d.rectangle((5, 2, 6, 11), "#c77dff")
    d.rectangle((12, 2, 13, 10), "#c77dff")
    d.ellipse((2, 10, 6, 14), "#e0b3ff")
    d.ellipse((9, 9, 13, 13), "#e0b3ff")


@icon
def binary(d):
    d.rectangle((1, 1, 14, 14), "#4c6fa8")
    d.rectangle((4, 1, 11, 5), "#c3ccd8")
    d.rectangle((8, 2, 9, 4), "#33435e")
    d.rectangle((3, 8, 12, 14), "#eef1f5")
    d.line((5, 10, 10, 10), "#8c97a8")
    d.line((5, 12, 10, 12), "#8c97a8")


@icon
def web(d):
    d.ellipse((1, 1, 14, 14), "#2f7fd0")
    d.polygon([(3, 4), (7, 2), (8, 5), (5, 8), (3, 7)], "#58c46a")
    d.polygon([(8, 8), (12, 7), (12, 10), (9, 13)], "#58c46a")


@icon
def telnet(d):
    d.rectangle((1, 2, 14, 12), "#8b9099")
    d.rectangle((3, 4, 12, 10), "#0c1f12")
    d.line((4, 5, 6, 7), "#5dff8a")
    d.line((6, 7, 4, 9), "#5dff8a")
    d.line((8, 9, 10, 9), "#5dff8a")
    d.rectangle((5, 13, 10, 14), "#6a6f78")


@icon
def mail(d):
    d.rectangle((0, 3, 15, 13), "#f4f1e6")
    d.line((0, 3, 7, 9), "#b08a3c")
    d.line((15, 3, 8, 9), "#b08a3c")
    d.rectangle((0, 3, 15, 13), outline="#d9b45a")


@icon
def other(d):
    d.rectangle((1, 4, 11, 14), "#26345a", "#c9d3e6")
    d.line((6, 9, 13, 2), "#8df0b1", 2)
    d.polygon([(8, 0), (15, 0), (15, 7)], "#8df0b1")


@icon
def error(d):
    d.line((3, 3, 12, 12), "#f0443c", 4)
    d.line((12, 3, 3, 12), "#f0443c", 4)


@icon
def capsule(d):
    d.ellipse((4, 0, 11, 8), "#f4f4fa")
    d.rectangle((4, 4, 11, 11), "#f4f4fa")
    d.rectangle((6, 4, 9, 7), "#42b8e8")
    d.polygon([(4, 8), (1, 12), (4, 12)], "#e2553f")
    d.polygon([(11, 8), (14, 12), (11, 12)], "#e2553f")
    d.rectangle((6, 12, 9, 13), "#ffb02e")
    d.rectangle((7, 14, 8, 15), "#ff7a1a")


@icon
def more(d):
    d.polygon([(1, 5), (8, 5), (8, 1), (15, 8), (8, 14), (8, 10), (1, 10)], "#6fe39a")


@icon
def page(d):
    d.polygon([(0, 3), (7, 5), (7, 14), (0, 12)], "#f4f1e6")
    d.polygon([(15, 3), (8, 5), (8, 14), (15, 12)], "#e3dfcf")
    for y in (6, 8, 10):
        d.line((2, y, 5, y + 1), "#4a5a78")
        d.line((10, y + 1, 13, y), "#4a5a78")


@icon
def back(d):
    d.polygon([(14, 5), (7, 5), (7, 1), (0, 8), (7, 14), (7, 10), (14, 10)], "#8fc7ff")


@icon
def forward(d):
    d.polygon([(1, 5), (8, 5), (8, 1), (15, 8), (8, 14), (8, 10), (1, 10)], "#8fc7ff")


@icon
def reload(d):
    d.ellipse((1, 1, 14, 14), "#6fe39a")
    d.ellipse((4, 4, 11, 11), (0, 0, 0, 0))
    d.rectangle((8, 0, 15, 7), (0, 0, 0, 0))
    d.polygon([(8, 0), (8, 5), (13, 3)], "#6fe39a")
    d.polygon([(8, 0), (8, 6), (12, 3)], "#6fe39a")


@icon
def up(d):
    d.polygon([(5, 15), (5, 8), (1, 8), (8, 0), (14, 8), (10, 8), (10, 15)], "#ffd878")


@icon
def home(d):
    d.polygon([(0, 8), (8, 1), (15, 8)], "#d9534a")
    d.rectangle((3, 8, 12, 14), "#f1e3c6")
    d.rectangle((7, 10, 9, 14), "#7a4a24")


@icon
def address(d):
    d.rectangle((0, 4, 15, 11), "#f4f4fa")
    d.rectangle((1, 5, 14, 10), "#1c2740")
    d.line((3, 6, 3, 9), "#9fe0ff")
    for x in (6, 9, 12):
        d.point((x, 9), "#9fe0ff")


@icon
def bookmark(d):
    d.polygon([(3, 0), (12, 0), (12, 15), (8, 11), (7, 11), (3, 15)], "#ff6f91")
    d.line((5, 2, 5, 9), "#ffb3c4")


@icon
def unbookmark(d):
    bookmark(d)
    d.line((1, 13, 14, 2), "#10131c", 5)
    d.line((1, 13, 14, 2), "#f4f4fa", 2)


@icon
def bookmarks(d):
    d.rectangle((0, 0, 15, 15), "#7a4a24")
    d.rectangle((1, 1, 14, 6), "#3a2416")
    d.rectangle((1, 9, 14, 14), "#3a2416")
    for x, top, colour in ((2, 2, "#ff6f91"), (5, 1, "#8fc7ff"), (8, 3, "#ffd878"), (11, 2, "#6fe39a")):
        d.rectangle((x, top, x + 1, 6), colour)
        d.rectangle((13 - x, top + 8, 14 - x, 14), colour)


def logo():
    """The icon in Luanti's menu: a gopher with a glowing visor over a neon grid."""
    size = 1024
    cyan, pink = (40, 225, 255), (255, 60, 170)

    def layer():
        img = Image.new("RGBA", (size, size))
        return img, ImageDraw.Draw(img)

    def glow(img, *radii):
        out = Image.new("RGBA", img.size)
        for radius in radii:
            out.alpha_composite(img.filter(ImageFilter.GaussianBlur(radius)))
        out.alpha_composite(img)
        return out

    shape = Image.new("L", (size, size))
    ImageDraw.Draw(shape).rounded_rectangle((40, 40, 983, 983), 210, 255)
    picture = Image.new("RGBA", (size, size), (9, 8, 24, 255))

    grid, d = layer()
    for x in range(-14, 15):
        d.line((512 + x * 34, 640, 512 + x * 190, 1024), (*pink, 255), 9)
    for i in range(7):
        y = 640 + 384 * (i / 6) ** 1.7
        d.line((0, y, size, y), (*pink, 255), 9)
    picture.alpha_composite(glow(grid, 22))

    fur, dark, light = "#b9783f", "#7c4a22", "#ecc796"
    body, d = layer()
    for side in (-1, 1):
        d.ellipse((512 + side * 225 - 90, 150, 512 + side * 225 + 90, 330), fur)
        d.ellipse((512 + side * 225 - 48, 192, 512 + side * 225 + 48, 288), dark)
    d.rounded_rectangle((232, 170, 792, 1100), 270, fur)
    d.ellipse((352, 560, 672, 800), light)
    d.rounded_rectangle((452, 730, 572, 850), 22, "#ffffff")
    d.line((512, 735, 512, 850), "#b9b3a8", 9)
    d.ellipse((440, 575, 584, 675), "#2a1712")
    halo = Image.new("RGBA", (size, size), (*cyan, 0))
    halo.putalpha(body.getchannel("A").filter(ImageFilter.GaussianBlur(34)).point(lambda a: a * 2 // 3))
    picture.alpha_composite(halo)
    picture.alpha_composite(body)

    visor, d = layer()
    d.rounded_rectangle((176, 330, 848, 540), 84, (*cyan, 255))
    picture.alpha_composite(glow(visor, 46, 20))
    band = Image.new("RGBA", (size, size))
    for y in range(350, 521):
        t = (y - 350) / 170
        ImageDraw.Draw(band).line((0, y, size, y), tuple(round(a + (b - a) * t) for a, b in zip((8, 60, 110), (190, 30, 130))) + (255,))
    inside = Image.new("L", (size, size))
    ImageDraw.Draw(inside).rounded_rectangle((200, 354, 824, 516), 62, 255)
    picture.paste(band, (0, 0), inside)
    shine, d = layer()
    d.polygon([(290, 354), (400, 354), (330, 516), (220, 516)], (255, 255, 255, 150))
    d.polygon([(440, 354), (475, 354), (405, 516), (370, 516)], (255, 255, 255, 110))
    picture.paste(Image.alpha_composite(picture, shine), (0, 0), inside)

    border, d = layer()
    d.rounded_rectangle((52, 52, 971, 971), 198, outline=(*cyan, 255), width=26)
    picture.alpha_composite(glow(border, 24))
    out = Image.new("RGBA", (size, size))
    out.paste(picture, (0, 0), shape)
    return out.resize((256, 256), Image.LANCZOS)


SYMBOLS = {ord(c) for c in "ȘșȚțƠơƯư–—‘’‚“”„†‡•…‰′″‹›€№™←↑→↓↔↕−√∞≈≠≤≥■□▪▫▲►▼◄◊○●☺☻☼♀♂♠♣♥♦♪♫♯"}


def wanted(code):
    if not 0x21 <= code or unicodedata.category(chr(code))[0] in "CZM":
        return False
    return (code <= 0x17F or 0x386 <= code <= 0x3CE or 0x400 <= code <= 0x45F
            or 0x1EA0 <= code <= 0x1EF9 or code in SYMBOLS)


def glyphs(font_path):
    font = ImageFont.truetype(font_path, 19)
    ascent, descent = font.getmetrics()
    top = (GLYPH_H - ascent - descent) // 2
    for code in filter(wanted, range(0x2700)):
        img = Image.new("L", (GLYPH_W, GLYPH_H))
        ImageDraw.Draw(img).text((0, top), chr(code), 255, font)
        white = Image.new("L", img.size, 255)
        Image.merge("LA", (white, img)).save(OUT / f"smolrunner_u{code:04x}.png", optimize=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, draw in ICONS.items():
        img = Image.new("RGBA", (16, 16))
        draw(ImageDraw.Draw(img))
        img.save(OUT / f"smolrunner_icon_{name}.png")

    # Building blocks: black with light that the game tints in the site's colour.
    def tile(name, size, light):
        img = Image.new("L", (size, size))
        img.putdata([round(min(1, light(x, y)) * 255) for y in range(size) for x in range(size)])
        img.save(OUT / f"smolrunner_{name}.png", optimize=True)

    def glow(distance, reach):
        return max(0, 1 - distance / reach) ** 2

    def rim(x, y, size):
        """Pixels to the nearest edge of the picture."""
        return min(x, y, size - 1 - x, size - 1 - y)

    tile("floor", 64, lambda x, y: 0.045 + (0.62 if rim(x, y, 64) == 0 else 0.22 * glow(rim(x, y, 64), 9)))
    tile("wall", 32, lambda x, y: 0.05 + (0.16 if x in (0, 31) else 0) + 0.1 * (y % 8 == 0))
    tile("trim", 32, lambda x, y: 0.86 + 0.14 * (rim(x, y, 32) > 4))
    tile("trim_side", 32, lambda x, y: 1 if y < 5 else 0.05 + 0.55 * glow(y - 5, 20))
    tile("pedestal", 32, lambda x, y: 1 if rim(x, y, 32) < 2 else 0.05 + 0.4 * glow(rim(x, y, 32) - 2, 9))

    g = Image.new("RGBA", (32, 48))
    d = ImageDraw.Draw(g)
    d.ellipse((6, 2, 11, 8), "#8a5a30")
    d.ellipse((20, 2, 25, 8), "#8a5a30")
    d.ellipse((5, 3, 26, 46), "#a8713f")
    d.ellipse((10, 20, 21, 44), "#e0bd8c")
    d.ellipse((8, 9, 14, 16), "#ffffff")
    d.ellipse((17, 9, 23, 16), "#ffffff")
    d.rectangle((11, 12, 12, 14), "#101010")
    d.rectangle((19, 12, 20, 14), "#101010")
    d.ellipse((13, 16, 18, 19), "#3a2416")
    d.rectangle((14, 20, 17, 23), "#ffffff")
    d.ellipse((3, 43, 13, 47), "#6e4523")
    d.ellipse((18, 43, 28, 47), "#6e4523")
    g.save(OUT / "smolrunner_gopher.png")
    logo().save(OUT.parents[2] / "menu/icon.png", optimize=True)
    if len(sys.argv) > 1:
        glyphs(sys.argv[1])


if __name__ == "__main__":
    main()
