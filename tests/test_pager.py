"""POCSAG pager: codeplug section 19 (cfw/docs/POCSAG.md, docs/CODEPLUG.md), channel option (CHEXT flags b3), RIC CSV, CLI"""
import json
import os
import struct
import subprocess
import sys

import pytest

from cps import codeplug as C, validate as V, import_csv as I

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VEC = os.path.join(HERE, "vectors")


def _sections(b):
    n = struct.unpack_from("<H", b, 16)[0]
    return {s[0]: s for s in (struct.unpack_from("<HHIII", b, 32 + 16 * i) for i in range(n))}


def _cp():
    cp = C.new_codeplug()
    cp.channels.append(C.Channel(name="PAGER", rx_hz=439987500, tx_hz=0, mode="FM", wide=False, pager=True))
    cp.pager = C.PagerSettings("listed", "normal", [C.PagerRic(1234567, "Home", 0b1001, 3), C.PagerRic(5, "", 0, 0)])
    return cp.normalize()


def test_layout_matches_firmware_struct():
    """328-byte record: u8 version 1, show, polarity, nric, 4 x 0, then 16 x {u32 ric, u8 funcs, u8 flags, char[12], u16 0}"""
    cp = _cp()
    b = C.encode(cp)
    sid, rs, cnt, off, _ = _sections(b)[19]
    assert (rs, cnt) == (328, 1)
    r = b[off:off + 328]
    assert r[:8] == bytes([1, 1, 1, 2, 0, 0, 0, 0])
    assert r[8:28] == struct.pack("<IBB", 1234567, 9, 3) + b"Home".ljust(12, b"\0") + b"\0\0"
    assert r[28:48] == struct.pack("<IBB", 5, 0, 0) + b"\0" * 14
    assert r[48:] == b"\0" * (328 - 48)
    d = C.decode(b)
    assert d.pager == cp.pager and d.channels[-1].pager and d.channels[-1].wide     # pager forces 25 kHz


def test_channel_flag_b3_and_fm_only():
    cp = _cp()
    b = C.encode(cp)
    _, rs, cnt, off, _ = _sections(b)[11]
    ext = [b[off + k * rs: off + (k + 1) * rs] for k in range(cnt)]
    e = [x for x in ext if struct.unpack_from("<H", x)[0] == len(cp.channels) - 1][0]
    assert e[3] == 8
    c = cp.channels[-1]
    c.mode = "DMR"
    C.normalize_channel(c)
    assert c.pager is False                     # not a DMR field: dropped


def test_defaults_write_no_section_and_old_version_ignored():
    cp = C.new_codeplug()
    assert 19 not in _sections(C.encode(cp))
    cp = _cp()
    b = bytearray(C.encode(cp))
    off = _sections(b)[19][3]
    b[off] = 2                                  # a future layout: decoded as defaults (firmware does the same)
    b[12:16] = struct.pack("<I", __import__("zlib").crc32(bytes(b[16:])) & 0xFFFFFFFF)
    assert C.decode(bytes(b)).pager == C.PagerSettings()


def test_more_than_16_rics_error_and_cut():
    cp = _cp()
    cp.pager.rics = [C.PagerRic(k) for k in range(17)]
    assert any(i.where == "pager" and "17 RICs" in i.msg for i in V.errors(V.validate(cp)))
    assert len(C.decode(C.encode(cp)).pager.rics) == 16


def test_validate_messages():
    cp = _cp()
    cp.channels[-1].tx_hz = 439987500
    cp.pager.rics += [C.PagerRic(2097152, "x"), C.PagerRic(1234567, "a" * 13), C.PagerRic(9, "ok", 16, 6)]
    msgs = [(i.level, i.where, i.msg) for i in V.validate(cp)]
    assert ("warn", "ch 3 PAGER", "pager channel is RX only: TX 439.98750 MHz is never used (set TX 0)") in msgs
    assert ("error", "pager RIC 3", "RIC 2097152 (0..2097151)") in msgs
    assert ("warn", "pager RIC 4", "RIC 1234567 listed twice") in msgs
    assert ("error", "pager RIC 4", "name 'aaaaaaaaaaaaa': up to 12 printable ASCII characters") in msgs
    assert ("error", "pager RIC 5", "function mask 16 (0..15)") in msgs
    assert ("error", "pager RIC 5", "alert 6 (0 off, 1..5 alert tone)") in msgs
    cp.pager.rics = [C.PagerRic(7, "Z", 1), C.PagerRic(6, "Z", 2), C.PagerRic(8, "Z", 1)]
    z = [i.where for i in V.validate(cp) if "all-zero codeword" in i.msg]
    assert z == ["pager RIC 1"]                 # RIC 0..7 + function 0: address word 0x00000000, the decoder drops it
    cp.pager.rics = []
    assert ("warn", "pager", "show listed RICs only, but no RIC is listed: no message is shown") in \
        [(i.level, i.where, i.msg) for i in V.validate(cp)]


def test_json_round_trip_and_unknown_field():
    cp = _cp()
    assert C.from_dict(C.to_dict(cp)).pager == cp.pager
    d = C.to_dict(cp)
    d["pager"]["rics"][0]["bogus"] = 1
    with pytest.raises(C.CodeplugError):
        C.from_dict(d)


def test_ric_csv():
    cp = _cp()
    t = I.export_rics(cp)
    assert t == "ric,name,functions,alert\n1234567,Home,03,3\n5,,-,0\n"
    assert I.read_rics(t) == cp.pager.rics
    want = [C.PagerRic(**r) for r in json.load(open(os.path.join(VEC, "pager_rics_in.json")))]
    assert I.read_rics(open(os.path.join(VEC, "pager_rics_in.csv"), newline="").read()) == want
    for bad in ("ric,name\nabc,x\n", "ric,name,functions\n1,x,E\n", "ric,alert\n1,maybe\n", "ric,alert\n1,6\n", "name,ric\nx,1\n"):
        with pytest.raises(I.CsvError):
            I.read_rics(bad)
    with pytest.raises(I.CsvError):
        I.sniff(t) == "ric" and I.import_csv(os.path.join(VEC, "pager_rics.csv"))


def test_channel_csv_pager_column():
    cp, _ = I.import_csv(os.path.join(VEC, "pager.csv"))
    assert [c.pager for c in cp.channels][-3:] == [True, True, False]
    assert cp.channels[-2].wide


def test_cli(tmp_path):
    f = str(tmp_path / "cp.json")
    C.save(_cp(), f)
    run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, "cfw_cps.py"), "pager", f] + list(a),
                                    capture_output=True, text=True)
    r = run("--import", os.path.join(VEC, "pager_rics.csv"), "--show", "all", "--polarity", "auto")
    assert r.returncode == 0, r.stdout + r.stderr
    p = C.load(f).pager
    assert len(p.rics) == 16 and p.show == "all" and p.polarity == "auto"
    out = str(tmp_path / "r.csv")
    assert run("--export", out).returncode == 0
    assert open(out).read() == open(os.path.join(VEC, "pager_rics.csv")).read()
    r = run()
    assert "RIC" in r.stdout and "pager channel 3 PAGER" in r.stdout
    assert run("--clear").returncode == 0 and C.load(f).pager == C.PagerSettings()


def test_cli_edit(tmp_path):
    f = str(tmp_path / "cp.json")
    cp = _cp()
    cp.pager = C.PagerSettings()
    for c in cp.channels:
        c.pager = False
    C.save(cp, f)
    run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, "cfw_cps.py"), "pager", f] + list(a),
                                    capture_output=True, text=True)
    r = run("--add", "1234567,Fire,AC,3", "--add", "99")
    assert r.returncode == 0, r.stdout + r.stderr
    p = C.load(f).pager
    assert [(x.ric, x.name, x.funcs, x.alert) for x in p.rics] == [(1234567, "Fire", 5, 3), (99, "", 15, 1)]
    assert run("--remove", "99").returncode == 0 and [x.ric for x in C.load(f).pager.rics] == [1234567]
    assert run("--remove", "99").returncode == 1                    # not listed
    assert run("--add", "2097152").returncode == 1                  # out of range: validate error, not saved
    assert len(C.load(f).pager.rics) == 1
    fm = next(i for i, c in enumerate(cp.channels) if c.mode == "FM")
    r = run("--channel-on", str(fm + 1))
    assert r.returncode == 0, r.stdout + r.stderr
    c = C.load(f).channels[fm]
    assert c.pager and c.wide
    if c.tx_hz:
        assert "RX only" in r.stdout
    nonfm = [i for i, c in enumerate(cp.channels) if c.mode != "FM"]
    if nonfm:
        assert run("--channel-on", str(nonfm[0] + 1)).returncode == 1
    assert run("--channel-on", "9999").returncode == 1
    assert run("--channel-off", str(fm + 1)).returncode == 0 and not C.load(f).channels[fm].pager
