"""Draws the integration's logo, in the Cassar & Son Industries style (the CSI mark's green monitor, blue stand,
plug and two-tone bolt), with a web page on the screen for the Joomla site:

    python tools/gen_logo.py

Writes custom_components/joomla/brand/icon.png (256 px) and icon@2x.png (512 px), the icon Home Assistant shows for
the integration, and images/logo_wordmark.png and logo_wordmark_dark.png (2048 x 512), the README's banner for light
and dark pages. Drawn 4 times larger, then reduced, for smooth edges. Needs Pillow and Windows' Segoe UI fonts.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = Path("C:/Windows/Fonts")

# The CSI mark's colours, as ha-nagweb's logo uses them.
GREEN = (141, 198, 63, 255)
BLUE = (0, 87, 170, 255)
BLUE_STAND = (21, 101, 176, 255)
BLUE_LIGHT = (47, 115, 186, 255)
PAGE = (255, 255, 255, 255)
LINE = (21, 101, 176, 255)
LINE_SOFT = (118, 163, 214, 255)
TITLE = {"light": BLUE, "dark": (110, 175, 245, 255)}
SUBTITLE = {"light": (70, 80, 92, 255), "dark": (200, 208, 216, 255)}

S = 4  # supersampling


def _p(points: list[tuple[float, float]], scale: float, dx: float = 0, dy: float = 0) -> list[tuple[float, float]]:
    return [((x + dx) * scale, (y + dy) * scale) for x, y in points]


def draw_mark(size: int) -> Image.Image:
    """The mark on a transparent square, size x size pixels (designed on a 512 grid)."""
    k = size * S / 512
    im = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
        return [x0 * k, y0 * k, x1 * k, y1 * k]

    # Stand: neck and base.
    d.rectangle(box(214, 384, 298, 436), fill=BLUE_STAND)
    d.rounded_rectangle(box(140, 424, 372, 472), radius=24 * k, fill=BLUE_STAND)

    # Screen: green frame, white page.
    d.rounded_rectangle(box(28, 52, 484, 392), radius=62 * k, fill=GREEN)
    d.rounded_rectangle(box(62, 86, 450, 358), radius=34 * k, fill=PAGE)

    # The web page: a header bar with three dots, a title, a picture and lines of text.
    d.rounded_rectangle(box(88, 108, 424, 140), radius=10 * k, fill=LINE)
    for i in range(3):
        cx = 106 + i * 20
        d.ellipse(box(cx - 6, 118, cx + 6, 130), fill=PAGE)
    d.rounded_rectangle(box(88, 160, 230, 178), radius=9 * k, fill=LINE)
    d.rounded_rectangle(box(88, 196, 170, 262), radius=8 * k, fill=LINE_SOFT)
    for y, x1 in ((282, 200), (306, 184), (330, 160)):
        d.rounded_rectangle(box(88, y, x1, y + 14), radius=7 * k, fill=LINE_SOFT)
    for y, x0 in ((160, 330), (196, 352), (222, 336), (246, 360)):
        d.rounded_rectangle(box(x0, y, 424, y + 14), radius=7 * k, fill=LINE_SOFT)
    for y, x0 in ((282, 318), (306, 340)):
        d.rounded_rectangle(box(x0, y, 424, y + 14), radius=7 * k, fill=LINE_SOFT)

    # Plug on the frame's lower edge, as in the CSI mark: the cord is the frame, a gap shows the prongs.
    d.rectangle(box(346, 352, 404, 398), fill=PAGE)
    d.rounded_rectangle(box(296, 344, 350, 406), radius=14 * k, fill=GREEN)
    d.rounded_rectangle(box(346, 360, 392, 372), radius=6 * k, fill=GREEN)
    d.rounded_rectangle(box(346, 378, 392, 390), radius=6 * k, fill=GREEN)

    # The bolt, crossing the screen, a white rim to lift it off the page, then its two tones.
    bolt = [(262, 72), (352, 72), (298, 196), (360, 196), (196, 410), (240, 252), (182, 252)]
    rim = 10
    d.polygon(_p(bolt, k), fill=PAGE, outline=PAGE, width=int(rim * 2 * k))
    d.polygon(_p(bolt, k), fill=BLUE_STAND)
    d.polygon(_p([(262, 72), (310, 72), (252, 214), (182, 252)], k), fill=BLUE_LIGHT)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def draw_wordmark(theme: str) -> Image.Image:
    """The banner: the mark, the name and what it does."""
    w, h = 2048, 512
    im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    mark = draw_mark(440).resize((440 * S, 440 * S), Image.Resampling.LANCZOS)
    im.alpha_composite(mark, (30 * S, 36 * S))
    d = ImageDraw.Draw(im)
    title = ImageFont.truetype(str(FONTS / "segoeuib.ttf"), 200 * S)
    sub = ImageFont.truetype(str(FONTS / "segoeui.ttf"), 66 * S)
    d.text((520 * S, 282 * S), "Joomla", font=title, fill=TITLE[theme], anchor="ls")
    d.text((526 * S, 404 * S), "Your Joomla site, in Home Assistant", font=sub, fill=SUBTITLE[theme], anchor="ls")
    return im.resize((w, h), Image.Resampling.LANCZOS)


def main() -> None:
    brand = ROOT / "custom_components" / "joomla" / "brand"
    images = ROOT / "images"
    brand.mkdir(parents=True, exist_ok=True)
    images.mkdir(exist_ok=True)
    draw_mark(256).save(brand / "icon.png", optimize=True)
    draw_mark(512).save(brand / "icon@2x.png", optimize=True)
    draw_wordmark("light").save(images / "logo_wordmark.png", optimize=True)
    draw_wordmark("dark").save(images / "logo_wordmark_dark.png", optimize=True)
    for path in (brand / "icon.png", brand / "icon@2x.png", images / "logo_wordmark.png", images / "logo_wordmark_dark.png"):
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
