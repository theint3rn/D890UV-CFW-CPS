"""Colour themes for the cfw (both radios): palette generator, presets and the codeplug theme record (section 17).

One algorithm, also in web/js/theme.js; tests/vectors/themes.json checks that both give the same bytes.
Rules that keep Python and JS identical: only + - * / on doubles, Math.pow for the WCAG luminance, rounding with
floor(x + 0.5), no library colour code.

Roles (index = position in the firmware table app/theme.h; the default = today's cfw colours):
"""
import math
import struct
import zlib

# role, default RGB888 (the cfw's RGB() values before 2026-12-04), what it colours
ROLES = [
    ("bg",        (0, 0, 0),       "screen background"),
    ("text",      (255, 255, 255), "normal text"),
    ("dim",       (110, 110, 110), "dim text, hints"),
    ("accent",    (0, 200, 220),   "accent: VFO label, info popups, board name, menu values"),
    ("value",     (250, 210, 0),   "highlighted values: frequency, voice call, cursor, scroll bar"),
    ("header",    (30, 80, 200),   "header / status bar"),
    ("title",     (250, 210, 0),   "header title"),
    ("header_text", (255, 255, 255), "clock, battery volts and SMS icon on the header"),
    ("bar",       (40, 40, 48),    "soft-key bar"),
    ("bar_text",  (255, 255, 255), "soft-key text"),
    ("hl",        (0, 200, 220),   "menu / list highlight"),
    ("hl_text",   (0, 0, 0),       "text on the highlight"),
    ("rx",        (40, 200, 60),   "RX / carrier / OK (green, hue-locked)"),
    ("tx",        (230, 30, 30),   "TX / error (red, hue-locked)"),
    ("warn",      (255, 140, 0),   "warning (orange, hue-locked)"),
    ("mode_ok",   (40, 200, 60),   "mode badge: mode works"),
    ("mode_part", (255, 140, 0),   "mode badge: decode only"),
    ("mode_no",   (230, 30, 30),   "mode badge: not available"),
    ("badge_off", (110, 110, 110), "RX badge without a carrier"),
    ("badge_text", (0, 0, 0),      "text on the RX and mode badges"),
    ("tx_text",   (255, 255, 255), "text on the TX badge"),
    ("icon",      (255, 255, 255), "battery icon frame"),
    ("icon_off",  (40, 40, 48),    "empty battery segments"),
    ("popup",     (0, 0, 0),       "popup background (the frame takes the popup's own colour)"),
    ("line",      (40, 40, 48),    "separator lines, scroll bar track"),
]
NAMES = [r[0] for r in ROLES]
N = len(ROLES)
IDX = {n: i for i, n in enumerate(NAMES)}
SEMANTIC = ("rx", "tx", "warn", "mode_ok", "mode_part", "mode_no")
PRESETS = ["custom", "default", "dark", "light", "contrast"]      # record byte `select`; firmware RS order: TH_SEL_*
PRESET_BASE = {"dark": (0x3478F6, False), "light": (0x1E5AC8, True)}
MIN_CONTRAST = 4.5
# (foreground, background): fixed automatically when generated, warned when a manual colour breaks it
PAIRS = [("text", "bg"), ("dim", "bg"), ("accent", "bg"), ("value", "bg"), ("rx", "bg"), ("tx", "bg"), ("warn", "bg"),
         ("title", "header"), ("header_text", "header"), ("bar_text", "bar"), ("hl_text", "hl"),
         ("badge_text", "badge_off"), ("badge_text", "mode_ok"), ("badge_text", "mode_part"), ("badge_text", "mode_no"),
         ("tx_text", "tx"), ("text", "popup"), ("accent", "popup")]
# text drawn on the header with the generic roles (LOCK, SCAN, MON, BB, battery percent): warned, not fixed
WARN_PAIRS = [("warn", "header"), ("value", "header"), ("rx", "header"), ("dim", "header"), ("tx", "header")]
REC_SIZE = 64
VERSION = 1


def rnd(x):
    return int(math.floor(x + 0.5))


# ---------------------------------------------------------------- colour maths

def q565(rgb):
    """RGB888 tuple -> RGB565 the way the firmware's RGB() macro does it (truncation)."""
    r, g, b = rgb
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def x565(c):
    """RGB565 -> RGB888 the panel shows (bit replication)."""
    r5, g6, b5 = (c >> 11) & 31, (c >> 5) & 63, c & 31
    return ((r5 << 3) | (r5 >> 2), (g6 << 2) | (g6 >> 4), (b5 << 3) | (b5 >> 2))


def hexrgb(rgb):
    return "#%02X%02X%02X" % tuple(rgb)


def parse_hex(s):
    s = s.strip().lstrip("#")
    if len(s) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in s):
        raise ValueError("colour must be #RRGGBB: %r" % s)
    v = int(s, 16)
    return (v >> 16, (v >> 8) & 255, v & 255)


def _lin(v8):
    c = v8 / 255.0
    return c / 12.92 if c <= 0.04045 else math.pow((c + 0.055) / 1.055, 2.4)


def luminance565(c):
    r, g, b = x565(c)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a, b):
    """WCAG contrast ratio of two RGB565 colours as the panel shows them."""
    la, lb = luminance565(a), luminance565(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def rgb_to_hsl(rgb):
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2.0
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (2.0 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        h = (g - b) / d + (6.0 if g < b else 0.0)
    elif mx == g:
        h = (b - r) / d + 2.0
    else:
        h = (r - g) / d + 4.0
    return h / 6.0, s, l


def _hue(p, q, t):
    if t < 0:
        t += 1.0
    if t > 1:
        t -= 1.0
    if t < 1 / 6.0:
        return p + (q - p) * 6.0 * t
    if t < 0.5:
        return q
    if t < 2 / 3.0:
        return p + (q - p) * (2 / 3.0 - t) * 6.0
    return p


def hsl_to_rgb(h, s, l):
    h = h - math.floor(h)
    s = min(1.0, max(0.0, s))
    l = min(1.0, max(0.0, l))
    if s == 0:
        v = rnd(l * 255)
        return (v, v, v)
    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q
    return tuple(rnd(_hue(p, q, h + k) * 255) for k in (1 / 3.0, 0.0, -1 / 3.0))


def clamp(x, a, b):
    return min(b, max(a, x))


# ---------------------------------------------------------------- generator

def default_colors():
    return [q565(r[1]) for r in ROLES]


def high_contrast():
    """Hand-made preset: black, white and full colours."""
    t = {"bg": (0, 0, 0), "text": (255, 255, 255), "dim": (200, 200, 200), "accent": (0, 255, 255),
         "value": (255, 255, 0), "header": (0, 0, 0), "title": (255, 255, 0), "header_text": (255, 255, 255),
         "bar": (0, 0, 0), "badge_off": (160, 160, 160), "bar_text": (255, 255, 255), "hl": (255, 255, 0), "hl_text": (0, 0, 0),
         "rx": (0, 255, 0), "tx": (255, 64, 64), "warn": (255, 160, 0), "mode_ok": (0, 255, 0),
         "mode_part": (255, 160, 0), "mode_no": (255, 64, 64), "badge_text": (0, 0, 0), "tx_text": (0, 0, 0),
         "icon": (255, 255, 255), "icon_off": (90, 90, 90), "popup": (0, 0, 0), "line": (160, 160, 160)}
    return [q565(t[n]) for n in NAMES]


def _plan(h, s, l, light):
    """role -> (hue, saturation, lightness) before the contrast fix. Hues of the semantic roles are fixed."""
    G, R, O = 125 / 360.0, 0.0, 30 / 360.0
    sb = min(s, 0.5)
    sa = max(s, 0.55)
    h2 = h + 30 / 360.0
    if not light:
        p = {"bg": (h, sb * 0.6, 0.07), "text": (h, 0.15, 0.94), "dim": (h, 0.10, 0.65),
             "accent": (h, sa, clamp(l, 0.55, 0.72)), "value": (h2, max(s, 0.6), 0.70),
             "header": (h, max(s, 0.45), 0.22), "title": (h2, 0.9, 0.82), "header_text": (h, 0.10, 0.96),
             "bar": (h, sb * 0.5, 0.17), "bar_text": (h, 0.15, 0.94), "hl": (h, sa, clamp(l, 0.45, 0.62)),
             "rx": (G, 0.70, 0.50), "tx": (R, 0.80, 0.58), "warn": (O, 0.95, 0.55),
             "icon": (h, 0.15, 0.94), "icon_off": (h, 0.15, 0.28), "popup": (h, sb * 0.6, 0.12),
             "line": (h, sb * 0.5, 0.22)}
    else:
        p = {"bg": (h, sb * 0.5, 0.96), "text": (h, 0.25, 0.10), "dim": (h, 0.12, 0.38),
             "accent": (h, sa, clamp(l, 0.28, 0.40)), "value": (h2, max(s, 0.6), 0.30),
             "header": (h, max(s, 0.5), 0.84), "title": (h, max(s, 0.6), 0.25), "header_text": (h, 0.25, 0.10),
             "bar": (h, sb * 0.5, 0.86), "bar_text": (h, 0.25, 0.10), "hl": (h, sa, clamp(l, 0.40, 0.55)),
             "rx": (G, 0.75, 0.28), "tx": (R, 0.80, 0.42), "warn": (O, 0.95, 0.33),
             "icon": (h, 0.25, 0.10), "icon_off": (h, 0.15, 0.78), "popup": (h, sb * 0.5, 0.92),
             "line": (h, sb * 0.5, 0.80)}
    p["mode_ok"], p["mode_part"], p["mode_no"] = (G, 0.70, 0.50), (O, 0.95, 0.55), (R, 0.80, 0.58)
    p["badge_off"] = (h, 0.08, 0.56) if not light else (h, 0.10, 0.72)
    return p


def _bw(h, bgs):
    """near-black or near-white, whichever gives the higher worst-case contrast against the colours in bgs."""
    dark, white = (h, 0.30, 0.06), (h, 0.10, 0.97)
    cd = min(contrast(q565(hsl_to_rgb(*dark)), b) for b in bgs)
    cw = min(contrast(q565(hsl_to_rgb(*white)), b) for b in bgs)
    return dark if cd >= cw else white


def _fix(hsl, bg):
    """move the lightness of hsl (hue and saturation kept) until the contrast against bg is >= MIN_CONTRAST.
    Tries the direction away from the background first. Returns (hsl, ok)."""
    h, s, l = hsl
    darker_first = luminance565(bg) > 0.18
    for down in ((True, False) if darker_first else (False, True)):
        ll = l
        for _ in range(60):
            ll = ll - 0.02 if down else ll + 0.02
            if ll < 0 or ll > 1:
                break
            if contrast(q565(hsl_to_rgb(h, s, ll)), bg) >= MIN_CONTRAST:
                return (h, s, ll), True
    return hsl, False


def generate(base, light=False, overrides=None):
    """base: '#RRGGBB' or (r, g, b). Returns (colors: list of N RGB565 ints, warnings: list of str).
    overrides: {role: '#RRGGBB'} applied after the generator; they are not changed, only checked."""
    rgb = parse_hex(base) if isinstance(base, str) else tuple(base)
    h, s, l = rgb_to_hsl(rgb)
    plan = _plan(h, s, l, light)
    warns = []
    col = {}

    def setc(n):
        col[n] = q565(hsl_to_rgb(*plan[n]))

    for n in plan:
        setc(n)
    for fg, bg in PAIRS:                                   # badge texts are chosen below
        if fg in ("hl_text", "badge_text", "tx_text"):
            continue
        c = contrast(col[fg], col[bg])
        if c < MIN_CONTRAST:
            new, ok = _fix(plan[fg], col[bg])
            plan[fg] = new
            setc(fg)
            c2 = contrast(col[fg], col[bg])
            warns.append("%s on %s %.2f:1 -> %s %.2f:1" % (fg, bg, c, "fixed" if ok else "still", c2))
    plan["hl_text"] = _bw(h, [col["hl"]])
    plan["badge_text"] = _bw(h, [col["badge_off"], col["mode_ok"], col["mode_part"], col["mode_no"]])
    plan["tx_text"] = _bw(h, [col["tx"]])
    for n in ("hl_text", "badge_text", "tx_text"):
        setc(n)
    for fg, bg in PAIRS:                                   # text on a badge / highlight still too weak: move the background
        if fg not in ("hl_text", "badge_text", "tx_text"):
            continue
        c = contrast(col[fg], col[bg])
        if c < MIN_CONTRAST:
            new, ok = _fix(plan[bg], col[fg])
            plan[bg] = new
            setc(bg)
            warns.append("%s under %s %.2f:1 -> %s %.2f:1" % (bg, fg, c, "fixed" if ok else "still", contrast(col[fg], col[bg])))
    out = [col[n] for n in NAMES]
    for k, v in sorted((overrides or {}).items()):
        if k not in IDX:
            raise ValueError("unknown theme role %r" % k)
        out[IDX[k]] = q565(parse_hex(v))
    warns += check(out, generated=not overrides)
    return out, warns


def check(colors, generated=False):
    """contrast warnings for a finished table (PAIRS below MIN_CONTRAST, WARN_PAIRS below 3:1)."""
    w = []
    for fg, bg in PAIRS:
        c = contrast(colors[IDX[fg]], colors[IDX[bg]])
        if c < MIN_CONTRAST and not generated:
            w.append("%s on %s only %.2f:1 (needs %.1f:1)" % (fg, bg, c, MIN_CONTRAST))
        elif c < MIN_CONTRAST:
            w.append("%s on %s only %.2f:1 after the fix" % (fg, bg, c))
    for fg, bg in WARN_PAIRS:
        c = contrast(colors[IDX[fg]], colors[IDX[bg]])
        if c < 3.0:
            w.append("%s text on %s %.2f:1 (status bar, below 3:1)" % (fg, bg, c))
    return w


def preset_colors(name):
    if name == "default":
        return default_colors()
    if name == "contrast":
        return high_contrast()
    base, light = PRESET_BASE[name]
    return generate("#%06X" % base, light)[0]


# ---------------------------------------------------------------- codeplug record (section 17)
#   u16 version (1), u8 count (25), u8 flags (b0 light, b1 manual colours), u32 base 0x00RRGGBB,
#   u16 colors[25] (RGB565, role order), u8 select (PRESETS index: 0 custom = these colours), u8 reserved,
#   u32 CRC-32 (IEEE) of bytes 0..59

def encode_record(colors, base_rgb, light, manual, select):
    b = struct.pack("<HBBI", VERSION, N, (1 if light else 0) | (2 if manual else 0), base_rgb)
    b += struct.pack("<%dH" % N, *colors) + struct.pack("<Bx", select)
    assert len(b) == REC_SIZE - 4
    return b + struct.pack("<I", zlib.crc32(b) & 0xFFFFFFFF)


def decode_record(b):
    """-> dict(colors, base_rgb, light, manual, select) or None when the record is bad (firmware: default theme)."""
    if len(b) != REC_SIZE or struct.unpack_from("<I", b, 60)[0] != zlib.crc32(b[:60]) & 0xFFFFFFFF:
        return None
    ver, n, fl, base = struct.unpack_from("<HBBI", b)
    if ver != VERSION or n != N:
        return None
    colors = list(struct.unpack_from("<%dH" % N, b, 8))
    return {"colors": colors, "base_rgb": base, "light": bool(fl & 1), "manual": bool(fl & 2), "select": b[58]}


def preview_rows(colors):
    """[(role, '#RRGGBB' shown on the panel, RGB565 hex)] for the quantisation preview."""
    return [(n, hexrgb(x565(c)), "%04X" % c) for n, c in zip(NAMES, colors)]
