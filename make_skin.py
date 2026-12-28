"""MPC Plugins Manager screen, drawn by code. Copyright (c) 2026 The Disk King. All rights reserved.

Writes the MPC touch screen (TUI.json + pictures) for every color theme, plus the plugin screenshot strip:
    skins/                       the screen: all themes in one TUI.json (each shown only while "Theme Pick" is on it,
                                 so switching is live) + pictures, copied into "Plugin Skins" by build.py
    skins/thumbs.png + Content/thumbs.txt   small screenshots of the plugins, one frame each (frame 0 = no picture)

Usage (after build.py has made build/params.json):
    python "plugins/MPC Plugins Manager/make_skin.py" [--no-thumbs]
    python tools/build.py "plugins/MPC Plugins Manager"
The screen is 1280 x 628. Parameter numbers come from build/params.json by name, so the C++ order is the truth.
"""
import hashlib
import io
import json
import os
import shutil
import sys
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SKINS = os.path.join(HERE, "skins")
THEMES_OUT = os.path.join(HERE, "Content", "Themes")
W, H = 1280, 628
ROWS = 3                                   # 3 big cards; roll a finger over them to scroll the list
CARD_Y0, CARD_H, CARD_GAP = 124, 136, 4
KEYS = "1234567890QWERTYUIOPASDFGHJKLZXCVBNM"   # 1.6: keyboard keys, must match kKeyChars in the C++ (then SPACE, DEL, CLEAR, DONE)
CHAT_KEYS = "1234567890QWERTYUIOPASDFGHJKLZXCVBNM?!',.-"   # 1.7: must match kChatChars in the C++
CHAT_QUICK = ["YO!", "NICE BEAT!", "WHAT PLUGIN IS THAT?"]   # must match kChatQuick
THUMB_W, THUMB_H = 200, 100                # one screenshot frame (shown at 236 x 118)
SHOT_X, SHOT_W, SHOT_H = 26, 236, 118
CATALOG = "https://mpcplugins.github.io/catalog.json"

# ------------------------------------------------------------------ themes (colors as RRGGBB)
THEMES = {
    "Disk King":     dict(bg="f5f5dc", panel="ece6cf", card="fffdf5", line="d9cfb2", text="4b3621", muted="8a7a62", accent="ea861a", accent_text="ffffff",
                          good="15803d", warn="b7791f", bad="dc2626", tab_on="4b3621", tab_on_text="ffffff", head="f5f5dc"),
    "Light":         dict(bg="e9e7e2", panel="f7f6f3", card="ffffff", line="d6d3cc", text="1b1c1f", muted="6b6b70", accent="d63a30", accent_text="ffffff",
                          good="2f8a5b", warn="b88400", bad="d63a30", tab_on="d8d5ce", tab_on_text="1b1c1f", head="f7f6f3"),
    "Dark":          dict(bg="0c0c0d", panel="161618", card="1d1d20", line="2e2e33", text="f2f2f2", muted="9a9aa2", accent="e5484d", accent_text="ffffff",
                          good="46c37b", warn="e0a100", bad="ff5a5a", tab_on="34343a", tab_on_text="ffffff", head="111113"),
    "Midnight":      dict(bg="0b1020", panel="121a30", card="17213b", line="27345a", text="e8edff", muted="8e9ac0", accent="4f7cff", accent_text="ffffff",
                          good="3ccf91", warn="f2b84b", bad="ff6b6b", tab_on="2a3a6a", tab_on_text="ffffff", head="0e1428"),
    "MPC Red":       dict(bg="101010", panel="1a1a1a", card="202020", line="333333", text="ffffff", muted="a0a0a0", accent="d31145", accent_text="ffffff",
                          good="3fbf6f", warn="f0a020", bad="ff3355", tab_on="d31145", tab_on_text="ffffff", head="141414"),
    "Studio Green":  dict(bg="0f1a14", panel="15241b", card="1b2e22", line="2c4636", text="e9f5ec", muted="93b39d", accent="34c46a", accent_text="0f1a14",
                          good="5fe08c", warn="e6c04a", bad="ff6b5a", tab_on="2c4636", tab_on_text="ffffff", head="122019"),
    "Ocean":         dict(bg="eaf4fb", panel="f6fbff", card="ffffff", line="c9dfee", text="0f2a3d", muted="5b7a90", accent="0b84d6", accent_text="ffffff",
                          good="13865a", warn="b07b00", bad="d6453a", tab_on="0f2a3d", tab_on_text="ffffff", head="f6fbff"),
    "Purple Haze":   dict(bg="150f22", panel="1e1631", card="261c3d", line="3a2d5c", text="f1eaff", muted="a796c9", accent="a259ff", accent_text="ffffff",
                          good="4fd18b", warn="f5b942", bad="ff5f7e", tab_on="3a2d5c", tab_on_text="ffffff", head="1a1229"),
    "Sunset":        dict(bg="fff3e8", panel="fff9f3", card="ffffff", line="f3d8c2", text="3a1f14", muted="8c6a5a", accent="ff6a3d", accent_text="ffffff",
                          good="2f8a5b", warn="c27c00", bad="d6343a", tab_on="3a1f14", tab_on_text="ffffff", head="fff9f3"),
    "High Contrast": dict(bg="000000", panel="000000", card="000000", line="ffffff", text="ffffff", muted="ffff00", accent="ffff00", accent_text="000000",
                          good="00ff66", warn="ffcc00", bad="ff3333", tab_on="ffffff", tab_on_text="000000", head="000000"),
}
DEFAULT_THEME = "Disk King"
THEME_ORDER = list(THEMES)

# ------------------------------------------------------------------ drawing helpers
FONT_BOLD = ["C:/Windows/Fonts/seguisb.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
FONT_BLACK = ["C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/ariblk.ttf"] + FONT_BOLD


def font(size, black=False):
    for f in (FONT_BLACK if black else FONT_BOLD):
        if os.path.isfile(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def rgb(h, a=255):
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


SYMBOLS = "\u2713\u26a0\u2191\u2193\u21ba\u2605\u2606"


def symbol_font(size):
    for f in ("C:/Windows/Fonts/seguisym.ttf", "C:/Windows/Fonts/segoeui.ttf"):
        if os.path.isfile(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def text_center(d, box, text, colour, size, black=False):
    x0, y0, x1, y1 = box
    if text and text[0] in SYMBOLS:           # draw the symbol with a symbol font, then the words
        sym, rest = text[0], text[1:].lstrip()
        s = size
        while s > 9:
            f, fs = font(s, black), symbol_font(s)
            tw = d.textlength(rest, font=f) + d.textlength(sym + " ", font=fs)
            if tw <= (x1 - x0) - 12:
                break
            s -= 1
        l, t, r, b = d.textbbox((0, 0), rest, font=f)
        tx = x0 + ((x1 - x0) - tw) / 2
        ty = y0 + ((y1 - y0) - (b - t)) / 2 - t
        d.text((tx, ty), sym, font=fs, fill=colour)
        d.text((tx + d.textlength(sym + " ", font=fs), ty), rest, font=f, fill=colour)
        return
    s = size
    while s > 9:
        f = font(s, black)
        l, t, r, b = d.textbbox((0, 0), text, font=f)
        if r - l <= (x1 - x0) - 12:
            break
        s -= 1
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    d.text((x0 + ((x1 - x0) - (r - l)) / 2 - l, y0 + ((y1 - y0) - (b - t)) / 2 - t), text, font=f, fill=colour)


def pill(w, h, fill, outline=None, text=None, text_colour=None, size=18, radius=None, black=False, width=2):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius if radius is not None else h // 2 - 1, fill=fill, outline=outline, width=width)
    if text:
        text_center(d, (0, 0, w, h), text, text_colour, size, black)
    return img


def strip(frames):
    w, h = frames[0].size
    out = Image.new("RGBA", (w, h * len(frames)), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        out.paste(f, (0, i * h))
    return out


# ------------------------------------------------------------------ TUI.json building blocks
def bounds(x, y, w, h, focus=False, when="Always", only_when=None):
    b = {"version": 1, "acceptsHWFocus": "Yes" if focus else "No", "showWhenDataModelInvalid": "Show",
         "whenVisible": when, "boundsType": "Absolute", "bounds": "%d %d %d %d" % (x, y, w, h)}
    if only_when:                                     # shown only while these handles are valid (see main())
        b["version"] = 2
        b["additionalInvalidatingHandles"] = list(only_when)
    return b


def entry(name, typ, data, b, handle=None):
    return {"version": 2, "componentData": {"version": 1, "name": name, "type": typ, "data": data},
            "handle remapping": {"version": 1, "map": [{"key": "Data", "value": handle}] if handle else []}, "bounds": b}


def style(colour, size, bold=True, just="left verticallyCentred", case="Original", fontname="Titillium Web"):
    return {"version": 1, "font": {"version": 1, "name": fontname, "style": "SemiBold" if bold else "Regular", "height": float(size)},
            "colour": "ff" + colour, "justification": just, "case": case}


def label(name, param, x, y, w, h, colour, size, bold=True, just="left verticallyCentred"):
    return entry(name, "Label", {"version": 1, "textStyle": style(colour, size, bold, just), "type": "Value", "handleName": "Data"},
                 bounds(x, y, w, h), "Parameter %d" % param)


def fixed_text(name, text, x, y, w, h, colour, size, bold=True, just="left verticallyCentred"):
    return entry(name, "Label", {"version": 1, "textStyle": style(colour, size, bold, just), "type": "Text", "handleName": "Invalid", "text": text},
                 bounds(x, y, w, h))


def image(name, file, x, y, w, h):
    return entry(name, "Image", {"version": 2, "imageType": "Regular", "colour": "0", "image": file}, bounds(x, y, w, h))


def film(name, file, frames, param, x, y, w, h, only_when=None):
    return entry(name, "Image", {"version": 2, "imageType": "FilmStrip", "colour": "0", "image": file, "numFrames": frames, "handleName": "Data"},
                 bounds(x, y, w, h, only_when=only_when), "Parameter %d" % param)


def drag_area(name, file, param, x, y, w, h):
    """An invisible vertical-drag knob: rolling a finger over the cards moves the list position."""
    return entry(name, "Knob", {"version": 3, "knobType": "FilmStrip", "filmStrip": file, "numFrames": 2, "invert": False,
                                "dragOrientation": "Vertical", "handleName": "Data"}, bounds(x, y, w, h), "Parameter %d" % param)


def button(name, on, off, param, x, y, w, h, button_id=1, group=1):
    return entry(name, "Button", {"version": 2, "onImage": on, "offImage": off, "buttonId": button_id, "numButtonsInGroup": group,
                                  "handleName": "Data", "gestureBehaviour": "Instant"}, bounds(x, y, w, h, focus=False), "Parameter %d" % param)


# ------------------------------------------------------------------ one theme
def build_theme(name, idx, out, prefix):
    os.makedirs(out, exist_ok=True)
    c = THEMES[name]
    clear = (0, 0, 0, 0)

    # background: header, tab bar, cards, footer
    bg = Image.new("RGBA", (W, H), rgb(c["bg"]))
    d = ImageDraw.Draw(bg)
    d.rectangle((0, 0, W, 58), fill=rgb(c["head"]))
    d.line((0, 58, W, 58), fill=rgb(c["line"]), width=2)
    d.rounded_rectangle((16, 66, 1264, 116), radius=14, fill=rgb(c["panel"]), outline=rgb(c["line"]), width=2)
    for r in range(ROWS):
        y = CARD_Y0 + r * (CARD_H + CARD_GAP)
        d.rounded_rectangle((16, y, 1264, y + CARD_H), radius=12, fill=rgb(c["card"]), outline=rgb(c["line"]), width=2)
        d.rounded_rectangle((SHOT_X, y + 9, SHOT_X + SHOT_W, y + 9 + SHOT_H), radius=8, fill=rgb(c["panel"]))
    # a thin scroll guide on the right of the list
    d.rounded_rectangle((1268, CARD_Y0 + 8, 1274, CARD_Y0 + ROWS * (CARD_H + CARD_GAP) - 12), radius=3, fill=rgb(c["line"]))
    d.rectangle((0, 548, W, H), fill=rgb(c["head"]))
    d.line((0, 548, W, 548), fill=rgb(c["line"]), width=2)
    # title, drawn in (always visible)
    f1 = font(30, black=True)
    d.text((22, 9), "MPC", font=f1, fill=rgb(c["text"]))
    x = 22 + d.textlength("MPC ", font=f1)
    d.text((x, 9), "PLUGINS", font=f1, fill=rgb(c["accent"] if name != "High Contrast" else c["text"]))
    x += d.textlength("PLUGINS ", font=f1)
    d.text((x, 9), "MANAGER", font=f1, fill=rgb(c["text"]))
    d.text((24, 42), "BY THE DISK KING", font=font(11), fill=rgb(c["muted"]))
    bg.save(os.path.join(out, prefix + "bg.png"))

    # tabs (a 5-way radio group on "Show")
    tabs = ["TESTED & WORKING", "UNTESTED", "INSTALLED", "UPDATES", "REMOVED"]
    tab_w = [230, 150, 150, 150, 140]
    for i, t in enumerate(tabs):
        red = t == "UNTESTED"
        on = pill(tab_w[i], 40, rgb(c["bad"] if red else c["tab_on"]), None, ("\u26a0 " if red else "\u2713 " if i == 0 else "") + t,
                  rgb("ffffff" if red else c["tab_on_text"]), 15, radius=10)
        off = pill(tab_w[i], 40, clear, rgb(c["bad"]) if red else None, ("\u26a0 " if red else "\u2713 " if i == 0 else "") + t,
                   rgb(c["bad"] if red else c["muted"]), 15, radius=10)
        on.save(os.path.join(out, prefix + "tab%d_on.png" % i))
        off.save(os.path.join(out, prefix + "tab%d_off.png" % i))
    # blank pills that carry live text (sort, type, theme, page) and arrows
    pill(150, 40, rgb(c["card"]), rgb(c["line"]), None, None, radius=10).save(os.path.join(out, prefix + "pill150.png"))
    pill(170, 40, rgb(c["card"]), rgb(c["line"]), None, None, radius=10).save(os.path.join(out, prefix + "pill170.png"))
    pill(48, 48, rgb(c["card"]), rgb(c["line"]), "<", rgb(c["text"]), 22, radius=10).save(os.path.join(out, prefix + "prev.png"))
    pill(48, 48, rgb(c["card"]), rgb(c["line"]), ">", rgb(c["text"]), 22, radius=10).save(os.path.join(out, prefix + "next.png"))
    pill(150, 48, clear, rgb(c["warn"]), "UPDATE ALL", rgb(c["warn"]), 17, radius=10, black=True).save(os.path.join(out, prefix + "updall.png"))
    pill(88, 48, rgb(c["accent"]), None, "CHAT", rgb(c["accent_text"]), 17, radius=10, black=True).save(os.path.join(out, prefix + "chat.png"))
    pill(100, 48, clear, rgb(c["line"]), "GET LIST", rgb(c["text"]), 15, radius=10).save(os.path.join(out, prefix + "refresh.png"))
    pill(244, 48, clear, rgb(c["line"]), None, None, radius=10).save(os.path.join(out, prefix + "themebtn.png"))
    Image.new("RGBA", (244, 48), clear).save(os.path.join(out, prefix + "hittheme.png"))
    Image.new("RGBA", (180, 52), clear).save(os.path.join(out, prefix + "hit180.png"))   # see-through tap areas over live pictures
    Image.new("RGBA", (THUMB_W, THUMB_H), clear).save(os.path.join(out, prefix + "hitthumb.png"))
    strip([Image.new("RGBA", (8, 8), clear)] * 2).save(os.path.join(out, prefix + "clear2.png"))

    # per-card pictures that change: action button, badge, tested chip
    act = ["INSTALL", "UPDATE", "REMOVE", "RESTORE", "WORKING...", "NOT HERE", ""]
    frames = []
    for i, t in enumerate(act):
        if not t:
            frames.append(Image.new("RGBA", (180, 52), clear)); continue
        if t == "INSTALL": im = pill(180, 52, rgb(c["accent"]), None, "\u2193 " + t, rgb(c["accent_text"]), 18, radius=8, black=True)
        elif t == "UPDATE": im = pill(180, 52, rgb(c["good"]), None, "\u2191 " + t, rgb("ffffff"), 18, radius=8, black=True)
        elif t == "RESTORE": im = pill(180, 52, rgb(c["good"]), None, "\u21ba " + t, rgb("ffffff"), 18, radius=8, black=True)
        elif t == "REMOVE": im = pill(180, 52, clear, rgb(c["line"]), t, rgb(c["text"]), 17, radius=8)
        elif t == "WORKING...": im = pill(180, 52, rgb(c["panel"]), rgb(c["line"]), t, rgb(c["muted"]), 16, radius=8)
        else: im = pill(180, 52, clear, rgb(c["line"]), t, rgb(c["muted"]), 14, radius=8)
        frames.append(im)
    strip(frames).save(os.path.join(out, prefix + "action.png"))
    badges = [("", None), ("STABLE", c["muted"]), ("BETA", c["bad"]), ("UNTESTED", c["warn"]), ("INSTALLED", c["good"])]
    bimgs = [Image.new("RGBA", (110, 28), clear) if not t else pill(110, 28, clear, rgb(col), t, rgb(col), 13, radius=6) for t, col in badges]
    # 1.3: NEW from a maker you follow (filled, so it stands out)
    bimgs.append(pill(110, 28, rgb(c["accent"]), None, "\u2605 NEW", rgb(c["accent_text"]), 14, radius=6, black=True))
    strip(bimgs).save(os.path.join(out, prefix + "badge.png"))
    # 1.3: FOLLOW / FOLLOWING (the maker), on the details page
    strip([pill(180, 40, clear, rgb(c["accent"]), "\u2606 FOLLOW MAKER", rgb(c["accent"] if name != "High Contrast" else c["text"]), 15, radius=10, black=True),
           pill(180, 40, rgb(c["accent"]), None, "\u2605 FOLLOWING", rgb(c["accent_text"]), 15, radius=10, black=True)]).save(os.path.join(out, prefix + "follow.png"))
    Image.new("RGBA", (180, 40), clear).save(os.path.join(out, prefix + "hitfollow.png"))
    chips = [Image.new("RGBA", (300, 28), clear),
             pill(300, 28, clear, rgb(c["good"]), None, None, radius=6),
             pill(300, 28, clear, rgb(c["warn"]), None, None, radius=6)]
    strip(chips).save(os.path.join(out, prefix + "chip.png"))
    dot = [pill(14, 14, rgb(c["bad"]), None), pill(14, 14, rgb(c["good"]), None)]
    strip(dot).save(os.path.join(out, prefix + "online.png"))

    # ---------------- TUI.json
    kids = [image("background", prefix + "bg.png", 0, 0, W, H)]
    kids.append(label("status", idx["Status"], 330, 4, 560, 28, c["text"], 19, True, "horizontallyCentred verticallyCentred"))
    kids.append(label("status2", idx["Status 2"], 330, 30, 560, 24, c["muted"], 15, True, "horizontallyCentred verticallyCentred"))
    kids.append(film("online", prefix + "online.png", 2, idx["Online"], 900, 22, 14, 14))
    kids.append(label("storage", idx["Storage"], 922, 6, 340, 46, c["muted"], 17, True, "right verticallyCentred"))
    x = 24
    for i, wdt in enumerate(tab_w):
        kids.append(button("tab%d" % i, prefix + "tab%d_on.png" % i, prefix + "tab%d_off.png" % i, idx["Show"], x, 71, wdt, 40, i, 5))
        x += wdt + 6
    kids.append(label("upd count", idx["Update Count"], 24 + sum(tab_w[:4]) + 18 - 40, 71, 36, 40, c["warn"], 18, True, "left verticallyCentred"))
    kids.append(image("sort pill", prefix + "pill170.png", 920, 71, 170, 40))
    kids.append(label("sort", idx["Sort"], 920, 71, 170, 40, c["text"], 16, True, "horizontallyCentred verticallyCentred"))
    kids.append(button("sort btn", prefix + "hit180.png", prefix + "hit180.png", idx["Sort Tap"], 920, 71, 170, 40))
    kids.append(image("kind pill", prefix + "pill150.png", 1100, 71, 150, 40))
    kids.append(label("kind", idx["Type"], 1100, 71, 150, 40, c["text"], 16, True, "horizontallyCentred verticallyCentred"))
    kids.append(button("kind btn", prefix + "hit180.png", prefix + "hit180.png", idx["Type Tap"], 1100, 71, 150, 40))
    for r in range(ROWS):                              # card pictures and texts
        n = r + 1
        y = CARD_Y0 + r * (CARD_H + CARD_GAP)
        bank = "Thumb Bank %d" % n
        kids.append(film("thumbA%d" % n, "thumbsA.png", -1, idx["Thumb %d" % n], SHOT_X, y + 9, SHOT_W, SHOT_H,
                         only_when=["IndexedEnabling/0/2/Parameter %d" % idx[bank]]))
        kids.append(film("thumbB%d" % n, "thumbsB.png", -1, idx["Thumb %d" % n], SHOT_X, y + 9, SHOT_W, SHOT_H,
                         only_when=["IndexedEnabling/1/2/Parameter %d" % idx[bank]]))
        kids.append(label("name%d" % n, idx["Name %d" % n], 278, y + 6, 520, 40, c["text"], 28, True))
        kids.append(label("maker%d" % n, idx["Maker %d" % n], 278, y + 44, 250, 28, c["accent"] if name != "High Contrast" else c["text"], 17, True))
        kids.append(label("meta%d" % n, idx["Meta %d" % n], 532, y + 44, 270, 28, c["muted"], 17, False))
        kids.append(label("about1-%d" % n, idx["About A %d" % n], 278, y + 74, 520, 26, c["muted"], 17, False))
        kids.append(label("about2-%d" % n, idx["About B %d" % n], 278, y + 100, 520, 26, c["muted"], 17, False))
        kids.append(film("badge%d" % n, prefix + "badge.png", 6, idx["Badge %d" % n], 812, y + 10, 110, 28))
        kids.append(label("version%d" % n, idx["Version %d" % n], 924, y + 6, 150, 36, c["text"], 22, True, "right verticallyCentred"))
        kids.append(film("chip%d" % n, prefix + "chip.png", 3, idx["Chip %d" % n], 812, y + 50, 262, 28))
        kids.append(label("tested%d" % n, idx["Tested %d" % n], 818, y + 50, 250, 28, c["text"], 15, True, "horizontallyCentred verticallyCentred"))
        kids.append(label("stats%d" % n, idx["Stats %d" % n], 812, y + 88, 262, 30, c["muted"], 15, True, "left verticallyCentred"))
        kids.append(film("actimg%d" % n, prefix + "action.png", 7, idx["Action Look %d" % n], 1080, y + 42, 180, 52))
    # finger scrolling: an invisible drag strip over the cards, under the buttons (so buttons still take taps)
    kids.append(drag_area("scroll", prefix + "clear2.png", idx["Scroll"], 16, CARD_Y0, 1060, ROWS * (CARD_H + CARD_GAP) - CARD_GAP))
    Image.new("RGBA", (250, 28), clear).save(os.path.join(out, prefix + "hitmaker.png"))
    for r in range(ROWS):
        n = r + 1
        y = CARD_Y0 + r * (CARD_H + CARD_GAP)
        kids.append(button("act%d" % n, prefix + "hit180.png", prefix + "hit180.png", idx["Action %d" % n], 1080, y + 42, 180, 52))
    kids.append(button("prev", prefix + "prev.png", prefix + "prev.png", idx["Prev"], 24, 564, 48, 48))
    kids.append(label("page", idx["Page"], 76, 564, 150, 48, c["text"], 18, True, "horizontallyCentred verticallyCentred"))
    kids.append(button("next", prefix + "next.png", prefix + "next.png", idx["Next"], 230, 564, 48, 48))
    kids.append(label("summary", idx["Summary"], 292, 556, 364, 34, c["text"], 16, True))
    kids.append(label("phone", idx["Phone"], 292, 586, 250, 30, c["muted"], 13, False))
    kids.append(label("pin", idx["PIN"], 548, 586, 108, 30, c["text"], 14, True))
    kids.append(button("refresh", prefix + "refresh.png", prefix + "refresh.png", idx["Get List"], 664, 564, 100, 48))
    kids.append(button("update all", prefix + "updall.png", prefix + "updall.png", idx["Update All"], 770, 564, 150, 48))
    kids.append(button("chat btn", prefix + "chat.png", prefix + "chat.png", idx["Chat Tap"], 926, 564, 88, 48))
    kids.append(image("theme pill", prefix + "themebtn.png", 1020, 564, 244, 48))
    kids.append(label("theme", idx["Theme"], 1020, 564, 244, 48, c["text"], 15, True, "horizontallyCentred verticallyCentred"))
    kids.append(button("theme btn", prefix + "hittheme.png", prefix + "hittheme.png", idx["Theme Tap"], 1020, 564, 244, 48))
    kids = [k for k in kids if k]

    # ---------------- the details page (tap a card's picture). The cards hide while it is open.
    det = idx["Detail Open"]
    so = idx["Search Open"]
    list_parts = ("thumb", "name", "maker", "meta", "about", "badge", "version", "chip", "tested", "stats", "actimg", "act", "scroll")
    for k in kids:
        nm = k["componentData"]["name"]
        if nm.startswith(list_parts):
            b = k["bounds"]
            b["version"] = 2
            b["additionalInvalidatingHandles"] = b.get("additionalInvalidatingHandles", []) + ["IndexedEnabling/0/2/Parameter %d" % det,
                                                                                               "IndexedEnabling/0/2/Parameter %d" % so,
                                                                                               "IndexedEnabling/0/2/Parameter %d" % idx["Chat Open"]]
    # see-through tap areas over each card's picture open the page (on top of the scroll strip)
    Image.new("RGBA", (SHOT_W, SHOT_H), clear).save(os.path.join(out, prefix + "hitshot.png"))
    for r in range(ROWS):
        y = CARD_Y0 + r * (CARD_H + CARD_GAP)
        kids.append(button("open%d" % (r + 1), prefix + "hitshot.png", prefix + "hitshot.png", idx["Open %d" % (r + 1)], SHOT_X, y + 9, SHOT_W, SHOT_H))
        kids[-1]["bounds"]["version"] = 2
        kids[-1]["bounds"]["additionalInvalidatingHandles"] = ["IndexedEnabling/0/2/Parameter %d" % det, "IndexedEnabling/0/2/Parameter %d" % so,
                                                               "IndexedEnabling/0/2/Parameter %d" % idx["Chat Open"]]
    # the page's own background, with its headings drawn in
    top, bottom = CARD_Y0, CARD_Y0 + ROWS * (CARD_H + CARD_GAP) - CARD_GAP
    page = Image.new("RGBA", (1248, bottom - top), clear)
    pd = ImageDraw.Draw(page)
    pd.rounded_rectangle((0, 0, 1247, bottom - top - 1), radius=14, fill=rgb(c["card"]), outline=rgb(c["line"]), width=2)
    pd.rounded_rectangle((8, 60, 8 + 400, 60 + 200), radius=10, fill=rgb(c["panel"]))
    hf = font(14, black=True)
    pd.text((10, 276), "WHAT'S NEW", font=hf, fill=rgb(c["accent"] if name != "High Contrast" else c["text"]))
    pd.text((640, 276), "VERSIONS", font=hf, fill=rgb(c["accent"] if name != "High Contrast" else c["text"]))
    pd.line((10, 268, 1236, 268), fill=rgb(c["line"]), width=2)
    page.save(os.path.join(out, prefix + "detail_bg.png"))
    # 1.5: the same page scrolled down into MORE FROM <maker>: two rows of four tiles
    more = Image.new("RGBA", (1248, bottom - top), clear)
    md = ImageDraw.Draw(more)
    md.rounded_rectangle((0, 0, 1247, bottom - top - 1), radius=14, fill=rgb(c["card"]), outline=rgb(c["line"]), width=2)
    md.line((10, 56, 1236, 56), fill=rgb(c["line"]), width=2)
    # (no empty picture boxes: a tile shows only when it has a plugin)
    more.save(os.path.join(out, prefix + "more_bg.png"))
    Image.new("RGBA", (SHOT_W, SHOT_H), clear).save(os.path.join(out, prefix + "hittile.png"))
    pill(130, 44, rgb(c["panel"]), rgb(c["line"]), "\u2190 BACK", rgb(c["text"]), 16, radius=10, black=True).save(os.path.join(out, prefix + "back.png"))
    only = ["IndexedEnabling/1/2/Parameter %d" % det]
    def D(n):
        return idx[n]
    X0, Y0 = 16, top
    dk = [entry("detail bg", "Image", {"version": 2, "imageType": "Regular", "colour": "0", "image": prefix + "detail_bg.png"},
                bounds(X0, Y0, 1248, bottom - top, only_when=only))]
    more_on = "IndexedEnabling/1/2/Parameter %d" % D("Detail More")
    more_off = "IndexedEnabling/0/2/Parameter %d" % D("Detail More")
    dk[0]["bounds"]["version"] = 2
    dk[0]["bounds"]["additionalInvalidatingHandles"] = dk[0]["bounds"].get("additionalInvalidatingHandles", []) + [more_off]
    dk.append(entry("more bg", "Image", {"version": 2, "imageType": "Regular", "colour": "0", "image": prefix + "more_bg.png"},
                    bounds(X0, Y0, 1248, bottom - top, only_when=only + [more_on])))
    # roll a finger up on the page to scroll down into MORE FROM (under every button, so taps still work)
    dk.append(drag_area("dscroll", prefix + "clear2.png", D("Detail Scroll"), X0, Y0 + 56, 1248, bottom - top - 56))
    dk.append(button("back", prefix + "back.png", prefix + "back.png", D("Back"), X0 + 8, Y0 + 8, 130, 44))
    # MORE FROM tiles (shown only while scrolled down)
    for t in range(8):
        r, col = divmod(t, 4)
        tx, ty = X0 + 12 + col * 307, Y0 + 62 + r * 176
        bank = D("M Thumb Bank %d" % (t + 1))
        dk.append(film("mthumbA%d" % t, "thumbsA.png", -1, D("M Thumb %d" % (t + 1)), tx + 32, ty, SHOT_W, SHOT_H,
                       only_when=only + [more_on, "IndexedEnabling/0/2/Parameter %d" % bank]))
        dk.append(film("mthumbB%d" % t, "thumbsB.png", -1, D("M Thumb %d" % (t + 1)), tx + 32, ty, SHOT_W, SHOT_H,
                       only_when=only + [more_on, "IndexedEnabling/1/2/Parameter %d" % bank]))
        dk.append(label("mname%d" % t, D("M Name %d" % (t + 1)), tx, ty + SHOT_H + 4, 300, 28, c["text"], 17, True, "horizontallyCentred verticallyCentred"))
        dk[-1]["bounds"]["version"] = 2
        dk[-1]["bounds"]["additionalInvalidatingHandles"] = [more_on]
        # tap the picture to open it; everywhere else on the page (names, gaps) still scrolls
        dk.append(button("mopen%d" % t, prefix + "hittile.png", prefix + "hittile.png", D("M Open %d" % (t + 1)), tx + 32, ty, SHOT_W, SHOT_H))
        dk[-1]["bounds"]["version"] = 2
        dk[-1]["bounds"]["additionalInvalidatingHandles"] = [more_on]
    dk.append(label("mtitle", D("More Title"), X0 + 150, Y0 + 6, 700, 48, c["accent"] if name != "High Contrast" else c["text"], 26, True))
    dk[-1]["bounds"]["version"] = 2
    dk[-1]["bounds"]["additionalInvalidatingHandles"] = [more_on]
    dk.append(label("mhintup", D("More Hint"), X0 + 860, Y0 + 10, 376, 40, c["muted"], 15, True, "right verticallyCentred"))
    dk[-1]["bounds"]["version"] = 2
    dk[-1]["bounds"]["additionalInvalidatingHandles"] = [more_on]
    first_top = len(dk)                   # from here on: the top of the page only
    dk.append(film("dthumbA", "thumbsA.png", -1, D("D Thumb"), X0 + 8, Y0 + 60, 400, 200, only_when=only + ["IndexedEnabling/0/2/Parameter %d" % D("D Thumb Bank")]))
    dk.append(film("dthumbB", "thumbsB.png", -1, D("D Thumb"), X0 + 8, Y0 + 60, 400, 200, only_when=only + ["IndexedEnabling/1/2/Parameter %d" % D("D Thumb Bank")]))
    dk.append(label("dname", D("D Name"), X0 + 150, Y0 + 6, 560, 48, c["text"], 32, True))
    dk.append(film("dbadge", prefix + "badge.png", 6, D("D Badge"), X0 + 720, Y0 + 16, 110, 28))
    dk.append(label("dversion", D("D Version"), X0 + 840, Y0 + 10, 210, 40, c["text"], 24, True, "right verticallyCentred"))
    dk.append(label("dmaker", D("D Maker"), X0 + 424, Y0 + 62, 330, 28, c["accent"] if name != "High Contrast" else c["text"], 18, True))
    Image.new("RGBA", (330, 28), clear).save(os.path.join(out, prefix + "hitdmaker.png"))
    dk.append(label("dmeta", D("D Meta"), X0 + 760, Y0 + 62, 300, 28, c["muted"], 17, False))
    dk.append(film("dchip", prefix + "chip.png", 3, D("D Chip"), X0 + 424, Y0 + 94, 262, 28))
    dk.append(label("dtested", D("D Tested"), X0 + 430, Y0 + 94, 250, 28, c["text"], 15, True, "horizontallyCentred verticallyCentred"))
    dk.append(label("dstats", D("D Stats"), X0 + 700, Y0 + 94, 360, 28, c["muted"], 15, True))
    for i in range(6):
        dk.append(label("dabout%d" % i, D("D About %d" % (i + 1)), X0 + 424, Y0 + 128 + i * 22, 640, 22, c["text"], 16, False))
    for i in range(4):
        dk.append(label("dnew%d" % i, D("D New %d" % (i + 1)), X0 + 10, Y0 + 298 + i * 24, 600, 24, c["text"], 16, False))
    for i in range(4):
        dk.append(label("dhist%d" % i, D("D Hist %d" % (i + 1)), X0 + 640, Y0 + 298 + i * 24, 400, 24, c["muted"], 16, True))
    dk.append(film("dlook", prefix + "action.png", 7, D("D Look"), X0 + 1060, Y0 + 300, 180, 52))
    dk.append(button("daction", prefix + "hit180.png", prefix + "hit180.png", D("Detail Action"), X0 + 1060, Y0 + 300, 180, 52))
    # 1.3: follow this plugin's maker (top right of the page)
    dk.append(film("dfollow", prefix + "follow.png", 2, D("Fav Look"), X0 + 1060, Y0 + 10, 180, 40))
    dk.append(button("dfollowbtn", prefix + "hitfollow.png", prefix + "hitfollow.png", D("Fav Tap"), X0 + 1060, Y0 + 10, 180, 40))
    # the hint at the bottom of the top of the page: "6 more from <maker>: roll up"
    dk.append(label("mhint", D("More Hint"), X0 + 860, Y0 + 270, 376, 26, c["accent"] if name != "High Contrast" else c["text"], 15, True, "right verticallyCentred"))
    for k in dk[first_top:]:              # the top of the page hides while scrolled down
        b = k["bounds"]
        b["version"] = 2
        b["additionalInvalidatingHandles"] = b.get("additionalInvalidatingHandles", []) + [more_off]
    dk = [k for k in dk if k]
    # stacking (as on the main list): pictures and texts, then the finger-scroll strip ON TOP of them (or they catch
    # the finger and the page never scrolls), then the buttons on top of the strip so taps still work
    strip_ = [k for k in dk if k["componentData"]["name"] == "dscroll"]
    btns = [k for k in dk if k["componentData"]["type"] == "Button"]
    rest = [k for k in dk if k not in strip_ and k not in btns]
    dk = rest + strip_ + btns
    for k in dk:                          # everything on the page shows only while it is open
        b = k["bounds"]
        hs = b.get("additionalInvalidatingHandles", [])
        if only[0] not in hs:
            b["version"] = 2
            b["additionalInvalidatingHandles"] = hs + only
    kids += dk
    kids += search_parts(c, idx, out, prefix, name)
    kids += chat_parts(c, idx, out, prefix, name)
    # needs line(s) go under the description, in the warning colour
    for i in range(2):
        kids.append(label("dneeds%d" % i, D("D Needs %d" % (i + 1)), X0 + 1060 - 0, Y0 + 360 + i * 22, 180, 22, c["warn"], 13, True))
        kids[-1]["bounds"]["version"] = 2
        kids[-1]["bounds"]["additionalInvalidatingHandles"] = list(only) + ["IndexedEnabling/0/2/Parameter %d" % D("Detail More")]
    return kids


def magnifier(w, h, c):
    """The search button: a rounded pill with a drawn magnifying glass."""
    img = pill(w, h, rgb(c["card"]), rgb(c["line"]), None, None, radius=10)
    d = ImageDraw.Draw(img)
    cx, cy, r = w // 2 - 3, h // 2 - 3, 9
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=rgb(c["text"]), width=3)
    d.line((cx + 6, cy + 6, cx + 13, cy + 13), fill=rgb(c["text"]), width=4)
    return img


def search_parts(c, idx, out, prefix, name):
    """1.6: the magnifier in the top bar, and the keyboard that covers the cards while "Search Open" is on."""
    clear = (0, 0, 0, 0)
    acc = c["accent"] if name != "High Contrast" else c["text"]
    magnifier(44, 40, c).save(os.path.join(out, prefix + "search.png"))
    parts = [button("search btn", prefix + "search.png", prefix + "search.png", idx["Search Tap"], 872, 71, 44, 40)]
    X0, Y0, PW, PH = 16, CARD_Y0, 1248, ROWS * (CARD_H + CARD_GAP) - CARD_GAP
    KW, KH, KG, RY = 116, 72, 8, (74, 156, 238, 320)
    keys = {}                                      # key number -> (x, y, w, h, label), relative to the panel
    for i, ch in enumerate(KEYS):
        row = 0 if i < 10 else 1 if i < 20 else 2 if i < 29 else 3
        col = i - (0, 10, 20, 29)[row]
        keys[i] = (8 + col * (KW + KG), RY[row], KW, KH, ch)
    keys[36] = (8 + 7 * (KW + KG), RY[3], 2 * KW + KG, KH, "SPACE")
    keys[37] = (8 + 9 * (KW + KG), RY[2], KW, KH, "\u2190 DEL")
    keys[38] = (8 + 9 * (KW + KG), RY[3], KW, KH, "CLEAR")
    keys[39] = (920, 8, 320, 56, "DONE")
    panel = Image.new("RGBA", (PW, PH), clear)
    d = ImageDraw.Draw(panel)
    d.rounded_rectangle((0, 0, PW - 1, PH - 1), radius=14, fill=rgb(c["card"]), outline=rgb(c["line"]), width=2)
    d.rounded_rectangle((8, 8, 900, 64), radius=10, fill=rgb(c["panel"]), outline=rgb(acc), width=2)
    for k, (x, y, w, h, t) in keys.items():
        if k == 39:
            d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=10, fill=rgb(c["accent"]))
            text_center(d, (x, y, x + w, y + h), "\u2713 " + t, rgb(c["accent_text"]), 22, True)
        else:
            d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=10, fill=rgb(c["panel"]), outline=rgb(c["line"]), width=2)
            text_center(d, (x, y, x + w, y + h), t, rgb(c["muted"] if k >= 36 else c["text"]), 18 if k >= 36 else 28, True)
    panel.save(os.path.join(out, prefix + "keyboard.png"))
    flash = {}
    for (x, y, w, h, t) in keys.values():          # a key lights up while pressed
        if (w, h) not in flash:
            f = prefix + "keyon%dx%d.png" % (w, h)
            pill(w, h, rgb(c["accent"], 150), None, None, None, radius=10).save(os.path.join(out, f))
            Image.new("RGBA", (w, h), clear).save(os.path.join(out, prefix + "keyoff%dx%d.png" % (w, h)))
            flash[(w, h)] = f
    parts.append(image("kb bg", prefix + "keyboard.png", X0, Y0, PW, PH))
    parts.append(label("kb text", idx["Search Text"], X0 + 24, Y0 + 8, 660, 56, c["text"], 30, True))
    parts.append(label("kb count", idx["Search Count"], X0 + 690, Y0 + 8, 200, 56, acc, 20, True, "right verticallyCentred"))
    for k, (x, y, w, h, t) in sorted(keys.items()):
        parts.append(button("key%d" % k, flash[(w, h)], prefix + "keyoff%dx%d.png" % (w, h), idx["Key %d" % k], X0 + x, Y0 + y, w, h))
    for p in parts[1:]:                            # the keyboard shows only while it is open
        b = p["bounds"]
        b["version"] = 2
        b["additionalInvalidatingHandles"] = b.get("additionalInvalidatingHandles", []) + ["IndexedEnabling/1/2/Parameter %d" % idx["Search Open"]]
    return parts


def chat_parts(c, idx, out, prefix, name):
    """1.7: the chatroom, over the cards while "Chat Open" is on. Messages on the left, keyboard on the right."""
    clear = (0, 0, 0, 0)
    acc = c["accent"] if name != "High Contrast" else c["text"]
    X0, Y0, PW, PH = 16, CARD_Y0, 1248, ROWS * (CARD_H + CARD_GAP) - CARD_GAP
    R, KW, KH, KG = 614, 57, 50, 6                 # the keyboard's left edge, and its keys
    keys = {}                                      # chat key number -> (x, y, w, h, text drawn in)
    for i, ch in enumerate(CHAT_KEYS[:39]):        # 10 digits, 10, 9 letters, then 7 letters + ? ! '
        row = 0 if i < 10 else 1 if i < 20 else 2 if i < 29 else 3
        keys[i] = (R + (i - (0, 10, 20, 29)[row]) * (KW + KG), 106 + row * (KH + KG), KW, KH, ch)
    for i in range(3):
        keys[39 + i] = (R + i * (KW + KG), 330, KW, 36, CHAT_KEYS[39 + i])
    n = len(CHAT_KEYS)
    keys[n] = (R + 3 * (KW + KG), 330, 5 * KW + 4 * KG, 36, "SPACE")
    keys[n + 1] = (R + 9 * (KW + KG), 218, KW, KH, "DEL")
    keys[n + 2] = (R + 8 * (KW + KG), 330, 2 * KW + KG, 36, "CLEAR")
    keys[n + 3] = (R + 510, 8, 114, 46, None)                                   # SEND / JOIN (live text)
    for i, (x, w) in enumerate(((0, 100), (106, 184), (296, 328))):
        keys[n + 4 + i] = (R + x, 62, w, 36, CHAT_QUICK[i])
    for i, t in enumerate((None, None, None)):                                  # WHO, HIDE, MUTE (live texts)
        keys[n + 7 + i] = (R + i * 211, 374, 202, 36, t)
    keys[n + 10] = (462, 7, 130, 31, "LEAVE CHAT")                              # up top, next to LOUNGE (Jason 12-27)
    panel = Image.new("RGBA", (PW, PH), clear)
    d = ImageDraw.Draw(panel)
    d.rounded_rectangle((0, 0, PW - 1, PH - 1), radius=14, fill=rgb(c["card"]), outline=rgb(c["line"]), width=2)
    d.line((602, 10, 602, PH - 10), fill=rgb(c["line"]), width=2)
    d.line((12, 42, 592, 42), fill=rgb(c["line"]), width=2)
    d.rounded_rectangle((R, 8, R + 502, 54), radius=10, fill=rgb(c["panel"]), outline=rgb(acc), width=2)
    for k, (x, y, w, h, t) in keys.items():
        send = k == n + 3
        d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=9, fill=rgb(c["accent"] if send else c["panel"]), outline=None if send else rgb(c["line"]), width=2)
        if t:
            text_center(d, (x, y, x + w, y + h), t, rgb(acc if t == "LEAVE CHAT" else c["text"]), 24 if len(t) == 1 else 15, True)
    panel.save(os.path.join(out, prefix + "chat_bg.png"))
    parts = [image("chat bg", prefix + "chat_bg.png", X0, Y0, PW, PH),
             label("chat head", idx["Chat Head"], X0 + 14, Y0 + 6, 180, 34, acc, 20),
             label("chat note", idx["Chat Note"], X0 + 196, Y0 + 6, 256, 34, c["muted"], 16, True, "right verticallyCentred"),
             label("chat input", idx["Chat Input"], X0 + R + 14, Y0 + 8, 480, 46, c["text"], 22)]
    for i in range(12):
        y = Y0 + 47 + i * 30
        parts.append(label("chat who%d" % i, idx["Chat Who %d" % (i + 1)], X0 + 14, y, 156, 30, acc, 18))
        parts.append(label("chat line%d" % i, idx["Chat Line %d" % (i + 1)], X0 + 174, y, 418, 30, c["text"], 20))
    mid = "horizontallyCentred verticallyCentred"
    for k, param, col, size in ((n + 3, "Chat Send", c["accent_text"], 20), (n + 7, "Chat Who Look", c["text"], 15),
                                (n + 8, "Chat Hide", c["text"], 15), (n + 9, "Chat Mute", c["text"], 15)):
        x, y, w, h, t = keys[k]
        parts.append(label("chat txt%d" % k, idx[param], X0 + x, Y0 + y, w, h, col, size, True, mid))
    done = set()
    def tap(nm, param, x, y, w, h):
        on, off = "%scon%dx%d.png" % (prefix, w, h), "coff%dx%d.png" % (w, h)
        if (w, h) not in done:
            pill(w, h, rgb(c["accent"], 110), None, None, None, radius=9).save(os.path.join(out, on))
            Image.new("RGBA", (w, h), clear).save(os.path.join(out, off))
            done.add((w, h))
        parts.append(button(nm, on, off, idx[param], X0 + x, Y0 + y, w, h))
    for i in range(12):
        tap("chat row%d" % i, "Chat Row %d" % (i + 1), 8, 47 + i * 30, 588, 30)
    for k, (x, y, w, h, t) in sorted(keys.items()):
        tap("chat key%d" % k, "Chat Key %d" % k, x, y, w, h)
    for p in parts:
        p["bounds"]["version"] = 2
        p["bounds"]["additionalInvalidatingHandles"] = ["IndexedEnabling/1/2/Parameter %d" % idx["Chat Open"]]
    return parts


def qlinks(idx):
    """Q-Link 1 scrolls the list, Q-Link 2 changes the tab (both screen and program mode)."""
    screen = {"Q-Link %d" % i: -1 for i in range(1, 17)}
    screen["Q-Link 13"] = idx["Scroll"]
    screen["Q-Link 14"] = idx["Show"]
    program = {"Q-Link %d" % i: -1 for i in range(1, 17)}
    program["Q-Link 1"] = idx["Scroll"]
    program["Q-Link 2"] = idx["Show"]
    return {"version": 4, "info": {"version": 1, "type": "CompleteDescription"},
            "Screen Mode Q-Links": {"version": 4, "map": [{"Tab": 1, "SubTab": 1, "Bank Direction": "Column", "Q-Links": screen}]},
            "Program Mode Q-Links": program}


def name_tile(name, maker):
    """A clean tile with the plugin's name, for plugins without a picture of their own."""
    S = 3
    W_, H_ = THUMB_W * S, THUMB_H * S
    im = Image.new("RGB", (W_, H_), (24, 21, 19))
    d = ImageDraw.Draw(im)
    for y in range(H_):
        c = int(24 + 22 * y / H_)
        d.line((0, y, W_, y), fill=(c + 10, c + 2, c - 4))
    d.rounded_rectangle((6, 6, W_ - 7, H_ - 7), radius=20, outline=(234, 134, 26), width=4)
    words, lines = name.split(), []
    size = 64
    while size > 22:
        f = ImageFont.truetype("C:/Windows/Fonts/seguibl.ttf", size)
        lines, cur = [], ""
        for w in words:
            test = (cur + " " + w).strip()
            if d.textlength(test, font=f) <= W_ - 60:
                cur = test
            else:
                if cur: lines.append(cur)
                cur = w
        if cur: lines.append(cur)
        if len(lines) <= 2 and all(d.textlength(l, font=f) <= W_ - 60 for l in lines):
            break
        size -= 4
    total = len(lines) * size * 1.15
    y = (H_ - total) / 2 - 18
    for l in lines:
        d.text(((W_ - d.textlength(l, font=f)) / 2, y), l, font=f, fill=(245, 245, 220))
        y += size * 1.15
    fm = ImageFont.truetype("C:/Windows/Fonts/seguisb.ttf", 24)
    by = "by " + maker
    d.text(((W_ - d.textlength(by, font=fm)) / 2, H_ - 58), by, font=fm, fill=(234, 134, 26))
    return im.resize((THUMB_W, THUMB_H), Image.LANCZOS)


def make_thumbs(want):
    """Downloads every plugin's screenshot once and builds the strip. Frame 0 is the blank 'no picture' frame."""
    cache = os.path.join(HERE, "build", "thumb_cache")
    os.makedirs(cache, exist_ok=True)
    frames, ids = [Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))], []
    if want:
        cat = json.load(urllib.request.urlopen(CATALOG, timeout=60))
        own = os.path.join(HERE, "docs", "manager_icon_large.png")
        for p in sorted(cat["plugins"], key=lambda p: p["id"]):
            url = p.get("screenshot") or ""
            # keyed by the picture's address too, so a plugin's new picture replaces the old one
            path = os.path.join(cache, "%s-%s-%dx%d.png" % (p["id"], hashlib.sha1(url.encode()).hexdigest()[:10], THUMB_W, THUMB_H))
            if p["id"] == "mpc-plugins-manager" and os.path.isfile(own):       # our own tile
                Image.open(own).convert("RGB").resize((THUMB_W, THUMB_H), Image.LANCZOS).save(path)
                url = "local"
            tile = (not url.startswith("https://") and url != "local") or (p.get("screenshot_shared") and url != "local")
            if tile:                                  # no picture of its own: a name tile, so no card looks like another
                tpath = os.path.join(cache, "tile-%s-%dx%d.png" % (p["id"], THUMB_W, THUMB_H))
                if not os.path.exists(tpath):
                    name_tile(p["name"], p.get("maker", "")).save(tpath)
                frames.append(Image.open(tpath).convert("RGBA"))
                ids.append(p["id"] + "\t0")
                continue
            try:
                if not os.path.exists(path):
                    req = urllib.request.Request(urllib.parse.quote(url, safe=":/?&=%#~+"), headers={"User-Agent": "MPCPluginsManager-build"})
                    data = urllib.request.urlopen(req, timeout=30).read()
                    im = Image.open(io.BytesIO(data)).convert("RGB")
                    im.thumbnail((THUMB_W * 2, THUMB_H * 2))
                    # fill the frame, cropping the middle
                    scale = max(THUMB_W / im.width, THUMB_H / im.height)
                    im = im.resize((max(1, int(im.width * scale + .5)), max(1, int(im.height * scale + .5))), Image.LANCZOS)
                    l, t = (im.width - THUMB_W) // 2, (im.height - THUMB_H) // 2
                    im.crop((l, t, l + THUMB_W, t + THUMB_H)).save(path)
                frames.append(Image.open(path).convert("RGBA"))
                ids.append(p["id"] + "\t1")                 # 1 = a real picture
            except Exception as err:
                print("  no thumbnail for", p["id"], err)
    return frames, ids


def main():
    params_json = os.path.join(HERE, "build", "params.json")
    if not os.path.isfile(params_json):
        sys.exit("build/params.json missing: run tools/build.py on this plugin first")
    plist = json.load(open(params_json, encoding="utf-8"))["params"]
    idx = {p["name"]: i for i, p in enumerate(plist)}
    if "Theme Pick" not in idx:
        sys.exit("the plugin has no 'Theme Pick' parameter")
    frames, ids = make_thumbs("--no-thumbs" not in sys.argv)
    print("thumbnails:", len(ids))
    # two strips (A = first half of the plugins, B = the rest), so frames can be big without a huge picture.
    # The plugin computes the same split from thumbs.txt: half = (count + 1) // 2.
    half = (len(ids) + 1) // 2
    blank = frames[0]
    strip_a = [blank] + frames[1:1 + half]
    strip_b = [blank] + frames[1 + half:]
    strip_b += [blank] * (len(strip_a) - len(strip_b))
    for old in (SKINS, THEMES_OUT):
        if os.path.isdir(old):
            shutil.rmtree(old)
    os.makedirs(SKINS)
    n = len(THEME_ORDER)
    kids = []
    for i, name in enumerate(THEME_ORDER):
        for k in build_theme(name, idx, SKINS, "t%d_" % i):
            if "thumb" in k["componentData"]["name"]:              # card and details-page screenshots
                k["componentData"]["data"]["numFrames"] = len(strip_a)
            b = k["bounds"]
            # shown only while "Theme Pick" is on this theme: switching is live, no restart
            k["bounds"] = {"version": 2, "acceptsHWFocus": b["acceptsHWFocus"], "showWhenDataModelInvalid": b["showWhenDataModelInvalid"],
                           "whenVisible": b["whenVisible"], "boundsType": b["boundsType"], "bounds": b["bounds"],
                           "additionalInvalidatingHandles": b.get("additionalInvalidatingHandles", [])
                                                            + ["IndexedEnabling/%d/%d/Parameter %d" % (i, n, idx["Theme Pick"])]}
            kids.append(k)
    first = THEMES[DEFAULT_THEME]
    tui = {"pageData": {"version": 1, "componentDefinitions": {"version": 2, "importFiles": [], "localComponentDefinitions": []},
                        "replacementStrings": [{"key": "Parameter %d" % idx["Theme Pick"], "value": THEME_ORDER}],
                        "info": {"version": 1, "type": "CompleteDescription"},
                        "tabs": [{"version": 1, "tabName": "PLUGINS", "fnKeyIndex": 0, "fnKeySubIndex": 0,
                                  "componentDefinition": {"version": 2, "actions": [],
                                                          "backgroundData": {"version": 1, "focussed": {"version": 1, "colour": "ff" + first["bg"], "image": ""},
                                                                             "unfocussed": {"version": 1, "colour": "ff" + first["bg"], "image": ""}},
                                                          "ignoreMousePresses": False, "disableCoarseDataWheel": False, "componentsData": kids},
                                  "qlinkBoundsData": []}]}}
    json.dump(tui, open(os.path.join(SKINS, "TUI.json"), "w", encoding="utf-8"), separators=(",", ":"))
    json.dump(qlinks(idx), open(os.path.join(SKINS, "Q-Links.json"), "w", encoding="utf-8"), indent=1)
    strip(strip_a).save(os.path.join(SKINS, "thumbsA.png"), optimize=True)
    strip(strip_b).save(os.path.join(SKINS, "thumbsB.png"), optimize=True)
    os.makedirs(os.path.join(HERE, "Content"), exist_ok=True)
    open(os.path.join(HERE, "Content", "thumbs.txt"), "w", encoding="utf-8", newline="\n").write("\n".join(ids) + "\n")
    open(os.path.join(HERE, "Content", "themes.txt"), "w", encoding="utf-8", newline="\n").write("\n".join(THEME_ORDER) + "\n")
    print("themes:", n, "| components:", len(kids), "| TUI.json", os.path.getsize(os.path.join(SKINS, "TUI.json")) // 1024, "KB",
          "| files:", len(os.listdir(SKINS)))


if __name__ == "__main__":
    main()
