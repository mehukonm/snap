"""Main-bot player card.

A neon "glass" music-player card.  The accent colour changes on EVERY new song
(red -> orange -> yellow -> green -> blue -> purple -> pink, never the same twice
in a row).  Clone bots keep their own card (cplugin/utils/cthumbnail.py) - any
call that comes from a clone is forwarded there untouched.
"""
import math
import os
import random
import re

import aiofiles
import aiohttp
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from youtubesearchpython.__future__ import VideosSearch

from SHIVMUSIC import app

W, H = 1280, 720
ASSETS = "SHIVMUSIC/assets"

# name, main colour, second colour (gradient end)
THEMES = [
    ("blood_red", (255, 45, 55), (255, 125, 95)),
    ("fiery_orange", (255, 115, 25), (255, 195, 70)),
    ("yellow", (255, 215, 40), (255, 250, 150)),
    ("cyber_green", (35, 255, 130), (200, 255, 90)),
    ("sapphire_blue", (45, 150, 255), (70, 245, 255)),
    ("amethyst_purple", (175, 85, 255), (235, 130, 255)),
    ("pink", (255, 65, 155), (255, 145, 205)),
]
_last_theme = {"i": -1}


def next_theme():
    """A different colour than the previous song, every time."""
    choices = [i for i in range(len(THEMES)) if i != _last_theme["i"]]
    i = random.choice(choices)
    _last_theme["i"] = i
    return i


# ----------------------------------------------------------------- helpers
def _font(name, size):
    try:
        return ImageFont.truetype(f"{ASSETS}/{name}.ttf", size)
    except Exception:
        return ImageFont.load_default()


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _fit(draw, text, font_name, size, max_w, min_size=30):
    """Shrink, then ellipsize, so text always fits max_w."""
    text = str(text or "").strip() or "Unknown"
    while size > min_size:
        f = _font(font_name, size)
        if draw.textlength(text, font=f) <= max_w:
            return text, f
        size -= 2
    f = _font(font_name, min_size)
    if draw.textlength(text, font=f) > max_w:
        while len(text) > 3 and draw.textlength(text + "…", font=f) > max_w:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, f


def _glow(canvas, painter, color, radius=10, alpha=255, strength=1):
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    painter(ImageDraw.Draw(layer), tuple(color) + (alpha,))
    blur = layer.filter(ImageFilter.GaussianBlur(radius))
    for _ in range(strength):
        canvas.alpha_composite(blur)
    canvas.alpha_composite(layer)


def _rr(canvas, box, radius, fill=None, outline=None, width=1):
    """Translucent rounded rectangle that really blends with what is below."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    canvas.alpha_composite(layer)


def _clean_title(raw):
    t = re.sub(r"\s+", " ", str(raw or "")).strip()
    t = re.sub(r"[\U00010000-\U0010ffff]", "", t)  # emoji / astral symbols render as boxes
    return t or "Unknown Title"


def _pill(canvas, box, color, fill_alpha=70):
    r = (box[3] - box[1]) // 2
    _rr(canvas, box, r, fill=(0, 0, 0, 120))
    _rr(canvas, box, r, fill=tuple(color) + (fill_alpha // 3,), outline=tuple(color) + (190,), width=2)


# ------------------------------------------------------------------- icons
def _circle_btn(canvas, cx, cy, r, color, ring=2, fill=True):
    def p(d, c):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=c, width=ring)

    _glow(canvas, p, color, radius=6, alpha=200)
    if fill:
        ImageDraw.Draw(canvas, "RGBA").ellipse((cx - r + ring, cy - r + ring, cx + r - ring, cy + r - ring), fill=(8, 12, 16, 255))


def _icon_play(d, cx, cy, s, col):
    d.polygon([(cx - s * 0.35, cy - s * 0.5), (cx + s * 0.55, cy), (cx - s * 0.35, cy + s * 0.5)], fill=col)


def _icon_next(d, cx, cy, s, col, prev=False):
    k = -1 if prev else 1
    d.polygon([(cx - k * s * 0.45, cy - s * 0.4), (cx + k * s * 0.25, cy), (cx - k * s * 0.45, cy + s * 0.4)], fill=col)
    d.rectangle((cx + k * s * 0.3 - 2, cy - s * 0.4, cx + k * s * 0.3 + 2, cy + s * 0.4), fill=col)


def _icon_stop(d, cx, cy, s, col):
    d.rounded_rectangle((cx - s * 0.4, cy - s * 0.4, cx + s * 0.4, cy + s * 0.4), radius=3, fill=col)


def _icon_heart(d, cx, cy, s, col):
    r = s * 0.28
    d.ellipse((cx - s * 0.5, cy - s * 0.5, cx - s * 0.5 + 2 * r + 2, cy - s * 0.5 + 2 * r + 2), fill=col)
    d.ellipse((cx + s * 0.5 - 2 * r - 2, cy - s * 0.5, cx + s * 0.5, cy - s * 0.5 + 2 * r + 2), fill=col)
    d.polygon([(cx - s * 0.48, cy - s * 0.12), (cx + s * 0.48, cy - s * 0.12), (cx, cy + s * 0.5)], fill=col)


def _icon_shuffle(d, cx, cy, s, col):
    w = 3
    d.line([(cx - s * .5, cy - s * .3), (cx - s * .1, cy - s * .3), (cx + s * .1, cy + s * .3), (cx + s * .35, cy + s * .3)], fill=col, width=w, joint="curve")
    d.line([(cx - s * .5, cy + s * .3), (cx - s * .1, cy + s * .3), (cx + s * .1, cy - s * .3), (cx + s * .35, cy - s * .3)], fill=col, width=w, joint="curve")
    for y in (-.3, .3):
        d.polygon([(cx + s * .32, cy + s * (y - .15)), (cx + s * .55, cy + s * y), (cx + s * .32, cy + s * (y + .15))], fill=col)


def _icon_loop(d, cx, cy, s, col):
    d.rounded_rectangle((cx - s * .5, cy - s * .3, cx + s * .5, cy + s * .3), radius=int(s * .22), outline=col, width=3)
    d.polygon([(cx + s * .12, cy - s * .48), (cx + s * .38, cy - s * .3), (cx + s * .12, cy - s * .12)], fill=col)


def _icon_skip(d, cx, cy, s, col, label, forward):
    box = (cx - s * .45, cy - s * .45, cx + s * .45, cy + s * .45)
    d.arc(box, 40 if forward else 140, 320 if forward else 400, fill=col, width=3)
    ax = cx + s * .33 if forward else cx - s * .33
    k = 1 if forward else -1
    d.polygon([(ax - k * s * .18, cy - s * .62), (ax + k * s * .12, cy - s * .38), (ax - k * s * .2, cy - s * .2)], fill=col)
    f = _font("semibold", max(10, int(s * .42)))
    d.text((cx, cy + 1), label, font=f, fill=col, anchor="mm")


def _icon_volume(d, cx, cy, s, col):
    d.polygon([(cx - s * .5, cy - s * .2), (cx - s * .2, cy - s * .2), (cx + s * .1, cy - s * .5), (cx + s * .1, cy + s * .5), (cx - s * .2, cy + s * .2), (cx - s * .5, cy + s * .2)], fill=col)
    d.arc((cx - s * .1, cy - s * .35, cx + s * .5, cy + s * .35), -50, 50, fill=col, width=2)


# ------------------------------------------------------------------ render
def render_card(cover, title, channel, views, duration, theme_idx, bot_name, bot_user):
    """Pure PIL renderer (no network / telegram) -> RGB image."""
    _, c1, c2 = THEMES[theme_idx % len(THEMES)]
    cover = cover.convert("RGB")

    # background: blurred cover, heavily darkened, theme tinted
    bg = ImageOps.fit(cover, (W, H)).filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (4, 6, 10)), 0.82).convert("RGBA")
    tint = Image.new("RGBA", (W, H), tuple(c1) + (26,))
    bg.alpha_composite(tint)
    canvas = bg
    d = ImageDraw.Draw(canvas, "RGBA")

    # outer neon frame
    def frame(dr, c):
        dr.rounded_rectangle((18, 18, W - 18, H - 18), radius=42, outline=c, width=4)

    _glow(canvas, frame, c1, radius=12, alpha=230, strength=2)
    d = ImageDraw.Draw(canvas, "RGBA")
    _rr(canvas, (26, 26, W - 26, H - 26), 36, outline=tuple(c2) + (60,), width=1)

    # header: logo + name
    def logo(dr, c):
        dr.ellipse((58, 44, 98, 84), fill=c)

    _glow(canvas, logo, c1, radius=8, alpha=255)
    d = ImageDraw.Draw(canvas, "RGBA")
    d.ellipse((58, 44, 98, 84), fill=tuple(c1) + (255,))
    d.ellipse((66, 52, 90, 76), fill=_mix(c1, (0, 0, 0), 0.7) + (255,))
    d.polygon([(74, 58), (74, 70), (84, 64)], fill=(255, 255, 255, 255))
    name = (bot_name or "MUSIC").upper()[:22]
    f_logo = _font("font", 30)
    x = 116
    for ch in name:  # letter-spaced
        d.text((x, 64), ch, font=f_logo, fill=(245, 248, 250), anchor="lm")
        x += d.textlength(ch, font=f_logo) + 4

    # top-right pill
    _pill(canvas, (900, 44, 1226, 86), c1)
    d = ImageDraw.Draw(canvas, "RGBA")
    for i, hh in enumerate((8, 14, 10)):
        d.rectangle((926 + i * 7, 76 - hh, 929 + i * 7, 76), fill=tuple(c1) + (255,))
    d.text((960, 65), "HIGH QUALITY AUDIO", font=_font("semibold", 17), fill=(225, 230, 235), anchor="lm")

    # cover (rounded square with corner brackets)
    cx0, cy0, cs = 84, 122, 372
    sq = ImageOps.fit(cover, (cs, cs))
    mask = Image.new("L", (cs, cs), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, cs, cs), radius=38, fill=255)

    def cframe(dr, c):
        dr.rounded_rectangle((cx0 - 4, cy0 - 4, cx0 + cs + 4, cy0 + cs + 4), radius=42, outline=c, width=4)

    _glow(canvas, cframe, c1, radius=9, alpha=230)
    canvas.paste(sq.convert("RGBA"), (cx0, cy0), mask)
    d = ImageDraw.Draw(canvas, "RGBA")
    d.rounded_rectangle((cx0 - 4, cy0 - 4, cx0 + cs + 4, cy0 + cs + 4), radius=42, outline=tuple(c1) + (255,), width=3)
    bl = 34
    for (bx, by, sx, sy) in ((cx0 - 22, cy0 - 22, 1, 1), (cx0 + cs + 22, cy0 - 22, -1, 1), (cx0 - 22, cy0 + cs + 22, 1, -1), (cx0 + cs + 22, cy0 + cs + 22, -1, -1)):
        d.line([(bx, by + sy * bl), (bx, by), (bx + sx * bl, by)], fill=tuple(c2) + (255,), width=3)
    _pill(canvas, (cx0 + cs - 112, cy0 + cs - 52, cx0 + cs - 18, cy0 + cs - 16), c1)
    d = ImageDraw.Draw(canvas, "RGBA")
    d.text((cx0 + cs - 65, cy0 + cs - 34), "+ HQ", font=_font("semibold", 17), fill=(235, 240, 245), anchor="mm")

    # right glass panel
    px0, py0, px1, py1 = 500, 112, 1226, 520
    _rr(canvas, (px0, py0, px1, py1), 30, fill=(0, 0, 0, 95), outline=tuple(c1) + (80,), width=2)
    d = ImageDraw.Draw(canvas, "RGBA")

    # NOW PLAYING
    _pill(canvas, (528, 134, 716, 172), c1)
    d = ImageDraw.Draw(canvas, "RGBA")
    for i, hh in enumerate((8, 14, 10)):
        d.rectangle((548 + i * 6, 162 - hh, 550 + i * 6, 162), fill=tuple(c1) + (255,))
    d.text((580, 153), "NOW PLAYING", font=_font("semibold", 17), fill=(230, 235, 240), anchor="lm")

    # title
    t_txt, t_font = _fit(d, _clean_title(title), "font", 58, px1 - 528 - 28, 34)
    d.text((528, 214), t_txt, font=t_font, fill=(255, 255, 255), anchor="lm")
    # gradient underline
    for i in range(110):
        d.line([(528 + i, 258), (528 + i, 261)], fill=_mix(c1, c2, i / 110) + (255,), width=1)

    # info pills
    f_pill = _font("semibold", 18)
    chan, f_ch = _fit(d, channel, "semibold", 18, 230, 14)
    items = [(chan, f_ch, 290), (f"{views}", f_pill, 0), (f"{duration}", f_pill, 0)]
    x = 528
    for text, f, _w in items:
        tw = int(d.textlength(text, font=f))
        box = (x, 284, x + tw + 62, 322)
        _pill(canvas, box, c1)
        d = ImageDraw.Draw(canvas, "RGBA")
        d.ellipse((x + 18, 297, x + 30, 309), fill=tuple(c2) + (255,))
        d.text((x + 44, 303), text, font=f, fill=(235, 240, 245), anchor="lm")
        x = box[2] + 12

    # waveform (bars + glowing sine ribbons)
    wx0, wx1, wmid = 528, 1200, 428
    rnd = random.Random(f"{title}{duration}")
    n = 78
    bars = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bars)
    for i in range(n):
        t = i / (n - 1)
        env = 0.25 + 0.75 * math.sin(math.pi * t) ** 1.2
        hh = max(6, int((18 + rnd.random() * 58) * env))
        xx = wx0 + t * (wx1 - wx0)
        bd.rounded_rectangle((xx - 3, wmid - hh, xx + 3, wmid + hh), radius=3, fill=_mix(c1, c2, t) + (230,))
    canvas.alpha_composite(bars.filter(ImageFilter.GaussianBlur(7)))
    canvas.alpha_composite(bars)
    ribbon = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ribbon)
    for k, (amp, ph, wd) in enumerate(((42, 0.0, 3), (30, 1.3, 2), (52, 2.4, 2))):
        pts = []
        for j in range(0, wx1 - wx0 + 1, 4):
            t = j / (wx1 - wx0)
            y = wmid + amp * math.sin(2 * math.pi * (1.6 * t) + ph) * math.sin(math.pi * t) ** 0.8
            pts.append((wx0 + j, y))
        rd.line(pts, fill=_mix(c2, (255, 255, 255), 0.25 * k) + (235,), width=wd, joint="curve")
    canvas.alpha_composite(ribbon.filter(ImageFilter.GaussianBlur(5)))
    canvas.alpha_composite(ribbon)

    # progress bar
    d = ImageDraw.Draw(canvas, "RGBA")
    bx0, bx1, by = 84, 1196, 556
    _rr(canvas, (bx0, by - 3, bx1, by + 3), 3, fill=(255, 255, 255, 45))
    d = ImageDraw.Draw(canvas, "RGBA")

    def knob(dr, c):
        dr.ellipse((bx0 - 10, by - 10, bx0 + 10, by + 10), fill=c)

    _glow(canvas, knob, c2, radius=7, alpha=255)
    d = ImageDraw.Draw(canvas, "RGBA")
    d.ellipse((bx0 - 8, by - 8, bx0 + 8, by + 8), fill=(255, 255, 255, 255))
    f_t = _font("semibold", 20)
    d.text((bx0, by + 24), "0:00", font=f_t, fill=(235, 240, 245), anchor="lm")
    d.text((bx1, by + 24), str(duration), font=f_t, fill=(235, 240, 245), anchor="rm")

    # controls
    cy = 624
    col = tuple(c1) + (255,)
    white = (240, 244, 248, 255)
    for cx, icon, r in (
        (98, _icon_heart, 20), (160, _icon_stop, 20),
        (410, _icon_shuffle, 26), (480, lambda dd, a, b, s, c: _icon_next(dd, a, b, s, c, True), 26),
        (550, lambda dd, a, b, s, c: _icon_skip(dd, a, b, s, c, "10", False), 26),
        (730, lambda dd, a, b, s, c: _icon_skip(dd, a, b, s, c, "30", True), 26),
        (800, _icon_next, 26), (870, _icon_loop, 26),
    ):
        _circle_btn(canvas, cx, cy, r, c1, ring=2)
        _d = ImageDraw.Draw(canvas, "RGBA")
        icon(_d, cx, cy, r * 0.9, white if r >= 26 else col)

    # big play button (gradient ring)
    def big(dr, c):
        dr.ellipse((640 - 46, cy - 46, 640 + 46, cy + 46), outline=c, width=5)

    _glow(canvas, big, c2, radius=12, alpha=255, strength=2)
    d = ImageDraw.Draw(canvas, "RGBA")
    for i in range(34, 0, -1):
        d.ellipse((640 - i, cy - i, 640 + i, cy + i), fill=_mix(c1, c2, 1 - i / 34) + (255,))
    _icon_play(d, 645, cy, 30, (255, 255, 255, 255))

    # volume
    _icon_volume(d, 1050, cy, 20, white)
    _rr(canvas, (1080, cy - 3, 1200, cy + 3), 3, fill=(255, 255, 255, 45))
    d = ImageDraw.Draw(canvas, "RGBA")
    for i in range(80):
        d.line([(1080 + i, cy), (1080 + i + 1, cy)], fill=_mix(c1, c2, i / 80) + (255,), width=6)
    d.ellipse((1152, cy - 8, 1168, cy + 8), fill=(255, 255, 255, 255))

    # footer
    foot = f"@{bot_user}" if bot_user else (bot_name or "")
    d.text((W // 2, 693), foot.upper(), font=_font("semibold", 15), fill=tuple(c2) + (255,), anchor="mm")

    return canvas.convert("RGB")


# ------------------------------------------------------------ telegram glue
async def _fetch_cover(videoid, temp_path):
    results = VideosSearch(f"https://www.youtube.com/watch?v={videoid}", limit=1)
    data = await results.next()
    result = data["result"][0]
    title = result.get("title") or "Unknown Title"
    duration = str(result.get("duration") or "00:00")
    views = str((result.get("viewCount") or {}).get("short") or "Unknown")
    channel = str((result.get("channel") or {}).get("name") or "Unknown Artist")
    cover = None
    try:
        if result.get("thumbnails"):
            url = result["thumbnails"][0]["url"].split("?")[0]
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        async with aiofiles.open(temp_path, mode="wb") as f:
                            await f.write(await resp.read())
        if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
            cover = Image.open(temp_path).convert("RGB")
    except Exception as e:
        print(f"Thumbnail cover fetch failed: {e}")
    if cover is None:
        cover = Image.new("RGB", (1280, 720), (30, 30, 40))
    return cover, title, channel, views, duration


async def get_thumb(videoid, user_id, client=None, *args, **kwargs):
    # Clone bots keep their own card.
    if client is not None and client is not app:
        try:
            from SHIVMUSIC.cplugin.utils.cthumbnail import get_thumb as clone_thumb
            return await clone_thumb(videoid, user_id, client if not isinstance(client, str) else None)
        except Exception as e:
            print(f"Clone thumbnail error: {e}")
            return None

    os.makedirs("cache", exist_ok=True)
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(videoid))[:80] or "track"
    temp_path = f"cache/temp_{safe_id}.jpg"
    try:
        cover, title, channel, views, duration = await _fetch_cover(videoid, temp_path)
        idx = next_theme()  # new colour for every song
        final_path = f"cache/{safe_id}_{user_id}_{THEMES[idx][0]}.png"
        if not os.path.exists(final_path):
            img = render_card(
                cover, title, channel, views, duration, idx,
                getattr(app, "name", None) or "MUSIC", getattr(app, "username", None),
            )
            img.save(final_path, "PNG")
        return final_path
    except Exception as e:
        print(f"Thumbnail General Error: {e}")
        return None
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass
