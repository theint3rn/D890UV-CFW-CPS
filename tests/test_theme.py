"""Colour themes: generator (contrast, hue lock, determinism), presets, codeplug section 17, firmware preset header."""
import json
import os
import random
import struct
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from cps import codeplug as C, theme as T, validate as V  # noqa: E402

VEC = os.path.join(HERE, "vectors")


def test_default_is_the_old_cfw_palette():
    # gfx/gfx.h K_* = RGB() of these values; the firmware default table must equal them (byte-identical screens)
    old = {"bg": (0, 0, 0), "text": (255, 255, 255), "dim": (110, 110, 110), "line": (40, 40, 48), "header": (30, 80, 200),
           "accent": (0, 200, 220), "rx": (40, 200, 60), "value": (250, 210, 0), "warn": (255, 140, 0), "tx": (230, 30, 30)}
    d = T.default_colors()
    for k, rgb in old.items():
        assert d[T.IDX[k]] == T.q565(rgb), k
    assert T.q565((30, 80, 200)) == 0x1A99


@pytest.mark.parametrize("light", [False, True])
def test_generated_contrast_and_hue_lock(light):
    rnd = random.Random(5 + light)
    for _ in range(300):
        base = "#%06X" % rnd.randrange(1 << 24)
        cols, warns = T.generate(base, light)
        for fg, bg in T.PAIRS:
            assert T.contrast(cols[T.IDX[fg]], cols[T.IDX[bg]]) >= T.MIN_CONTRAST, (base, light, fg, bg, warns)
        for role, hue in (("rx", 125), ("tx", 0), ("warn", 30), ("mode_ok", 125), ("mode_no", 0), ("mode_part", 30)):
            h, s, l = T.rgb_to_hsl(T.x565(cols[T.IDX[role]]))
            dh = min(abs(h * 360 - hue), 360 - abs(h * 360 - hue))
            assert dh < 12 or s < 0.15 or l < 0.08 or l > 0.92, (base, role, h * 360)


def test_deterministic_and_fix_warns():
    a = T.generate("#FFFF00", True)
    assert a == T.generate("#FFFF00", True)
    assert any("fixed" in w for w in a[1])                 # yellow accent on a light background had to be darkened


def test_manual_colours_are_kept_and_warned():
    cols, warns = T.generate("#1E50C8", False, {"text": "#202020"})
    assert cols[T.IDX["text"]] == T.q565((0x20, 0x20, 0x20))
    assert any(w.startswith("text on bg only") for w in warns)


def test_quantisation_preview():
    rows = T.preview_rows(T.default_colors())
    assert rows[T.IDX["header"]] == ("header", T.hexrgb(T.x565(0x1A99)), "1A99")
    assert rows[T.IDX["header"]][1] == "#1851CE"          # RGB565 of (30, 80, 200) as the panel shows it
    assert len(rows) == T.N


def test_record_round_trip_and_crc():
    cols = T.generate("#336699")[0]
    r = T.encode_record(cols, 0x336699, False, False, 2)
    assert len(r) == T.REC_SIZE
    d = T.decode_record(r)
    assert d["colors"] == cols and d["select"] == 2 and d["base_rgb"] == 0x336699
    bad = bytearray(r)
    bad[9] ^= 0x10
    assert T.decode_record(bytes(bad)) is None
    assert T.decode_record(r[:-1]) is None


def test_codeplug_section_17():
    cp = C.new_codeplug()
    b0 = C.encode(cp)
    cp.theme = C.Theme("#C02060", False, "custom", {"bg": "#203040"})
    b = C.encode(cp)
    nsec = struct.unpack_from("<H", b, 16)[0]
    ids = [struct.unpack_from("<H", b, 32 + 16 * i)[0] for i in range(nsec)]
    assert C.SEC_THEME in ids and len(b) > len(b0)
    d = C.decode(b)
    assert d.theme == C.Theme("#C02060", False, "custom", {"bg": "#213042"})   # manual colour as the panel shows it
    assert C.encode(d) == b
    j = C.from_dict(json.loads(C.dumps_json(d)))
    assert C.encode(j) == b
    assert [i for i in V.validate(d) if i.where == "theme"]
    cp2 = C.new_codeplug()
    assert C.decode(C.encode(cp2)).theme is None           # no theme: no section, the radio keeps its own


def test_corrupt_record_decodes_without_theme():
    cp = C.new_codeplug()
    cp.theme = C.Theme("#336699")
    b = bytearray(C.encode(cp))
    nsec = struct.unpack_from("<H", b, 16)[0]
    for i in range(nsec):
        sid, rs, cnt, off, _ = struct.unpack_from("<HHIII", b, 32 + 16 * i)
        if sid == C.SEC_THEME:
            b[off + 9] ^= 1
    import zlib
    total = struct.unpack_from("<I", b, 8)[0]
    struct.pack_into("<I", b, 12, zlib.crc32(bytes(b[16:total])) & 0xFFFFFFFF)
    assert C.decode(bytes(b)).theme is None


def test_vectors_current():
    v = json.load(open(os.path.join(VEC, "themes.json")))
    for c in v["cases"]:
        cols, w = T.generate(c["base"], c["light"], c["overrides"])
        assert cols == c["colors"] and w == c["warnings"], c["base"]
    for n, cols in v["presets"].items():
        assert T.preset_colors(n) == cols


def test_firmware_preset_header_current():
    r = subprocess.run([sys.executable, os.path.join(HERE, "..", "tools", "gen_theme_presets.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_cli(tmp_path):
    out = tmp_path / "t.json"
    r = subprocess.run([sys.executable, os.path.join(HERE, "..", "cfw_cps.py"), "theme", "--base", "#FFFF00", "--light",
                        "--out", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "fixed" in r.stdout and "#" in r.stdout
    d = json.loads(out.read_text())
    assert d["base"] == "#FFFF00" and d["light"] is True and len(d["colors"]) == T.N
