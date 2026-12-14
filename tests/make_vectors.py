#!/usr/bin/env python3
"""Write the shared Python<->JS test vectors (tests/vectors/). The JS side (web/test/run_tests.mjs) must decode each
.d8cp to the .json, encode the .json to the same bytes, and produce the same validation issues and diff lines."""
import copy
from dataclasses import asdict
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from cps import codeplug as C, validate as V, diff as D, import_csv, import_rdt  # noqa: E402
from test_codeplug import sample  # noqa: E402
from conftest import RDT, PRIV, PVEC, SYNTH, SYNTH_CSV, SYNTH_CSV_D168, TEMPLATES  # noqa: E402

OUT = os.path.join(HERE, "vectors")
# vectors made from stock-CPS files (not shipped) go to $CFW_CPS_PRIVATE/vectors when that folder exists (conftest.py)


def put(name, cp, out=OUT, keep_created=False):
    cp.created = cp.created if keep_created else 1763600000
    b = C.encode(cp)
    open(os.path.join(out, name + ".d8cp"), "wb").write(b)
    open(os.path.join(out, name + ".json"), "w").write(C.dumps_json(cp))
    open(os.path.join(out, name + ".decoded.json"), "w").write(C.dumps_json(C.decode(b)))   # = .json unless lossy
    iss = [{"level": i.level, "where": i.where, "msg": i.msg} for i in V.validate(cp)]
    json.dump(iss, open(os.path.join(out, name + ".issues.json"), "w"), indent=1)


def diff_vector(name, cp, out=OUT):
    k2 = copy.deepcopy(cp)
    k2.channels[5].name = "CHANGED"
    k2.channels[7].rx_hz += 12500
    del k2.channels[-3:]
    k2.zones.append(C.Zone("NEW ZONE", [1, 2]))
    k2.settings.dmr_id = 9990001
    k2.pager = C.PagerSettings("listed", cp.pager.polarity, cp.pager.rics + [C.PagerRic(1234567, "PAGER", 3, 2)])
    json.dump({"old": name, "new": C.to_dict(k2), "lines": D.diff(cp, k2), "summary": D.summary(cp, k2)},
              open(os.path.join(out, "diff_%s.json" % name), "w"), indent=1)


def stock_set(lst, name, out=OUT):
    from cps import stock as ST
    cp = ST.from_stock(ST.read_csv_set(lst))
    open(os.path.join(out, name + ".d8cp"), "wb").write(C.encode(cp, for_radio=False))
    open(os.path.join(out, name + ".json"), "w").write(C.dumps_json(cp))


def theme_vectors(out=OUT):
    """colour themes: generator cases (themes.json) and two codeplugs with a theme record (section 17)"""
    import random
    from cps import theme as T
    rnd = random.Random(17)
    cases = [("#1E50C8", False, {}), ("#1E50C8", True, {}), ("#000000", False, {}), ("#FFFFFF", True, {}),
             ("#FFFF00", True, {}), ("#00FF00", False, {}), ("#C02060", False, {"bg": "#203040", "hl_text": "#808080"})]
    cases += [("#%06X" % rnd.randrange(1 << 24), bool(i % 2), {}) for i in range(200)]
    res = []
    for base, light, ov in cases:
        cols, w = T.generate(base, light, ov)
        res.append({"base": base, "light": light, "overrides": ov, "colors": cols, "warnings": w,
                    "record": T.encode_record(cols, int(base[1:], 16), light, bool(ov), 0).hex()})
    pre = {n: T.preset_colors(n) for n in T.PRESETS[1:]}
    json.dump({"cases": res, "presets": pre, "contrast": [[a, b, round(T.contrast(a, b), 9)] for a, b in
                                                           ((0, 0xFFFF), (0x065B, 0), (0x1A99, 0xFE80), (0x6B6D, 0))]},
              open(os.path.join(out, "themes.json"), "w"), indent=0)
    t1 = C.new_codeplug()
    t1.created = 1763600000
    t1.theme = C.Theme("#C02060", False, "custom", {"bg": "#203040"})
    put("theme", t1.normalize())
    t2 = C.new_codeplug("D168UV")
    t2.theme = C.Theme("#2E8B57", True, "dark", {})
    put("theme_d168", t2.normalize())


def m17_cp(model="D890UV"):
    """M17 options: section 18 settings, Codec 2 3200 / 1600 channel vocoders (CHEXT)"""
    cp = C.new_codeplug(model)
    cp.created = 1763600000
    cp.settings.callsign = "N0CALL"
    cp.channels += [
        C.Channel(name="M17 3200", rx_hz=433475000, tx_hz=433475000, mode="M17", m17_can=0, vocoder="Codec 2 3200"),
        C.Channel(name="M17 1600", rx_hz=433475000, tx_hz=433475000, mode="M17", m17_can=5, m17_dst="M17-M17 C",
                  vocoder="Codec 2 1600"),
        C.Channel(name="M17 AUTO", rx_hz=144937500, tx_hz=144937500, mode="M17", m17_can=16),
    ]
    cp.m17 = C.M17Settings("N0CALL/P", "text", "cfw M17 META text test, four blocks of 13 bytes.", "mobile",
                           False, True) if model == "D890UV" else C.M17Settings("XX0D168", "gnss", "", "handheld", True, False)
    return cp.normalize()


def m17_vectors(out=OUT):
    put("m17", m17_cp())
    put("m17_d168", m17_cp("D168UV"))
    open(os.path.join(out, "m17.csv"), "w").write(import_csv.export_csv(m17_cp()))


def pager_cp(model="D890UV"):
    """POCSAG pager: section 19 (show listed, polarity, 16 RICs incl. the edges) and pager channels (CHEXT flags b3)"""
    cp = C.new_codeplug(model)
    cp.created = 1763600000
    cp.channels += [
        C.Channel(name="PAGER 439.9875", rx_hz=439987500, tx_hz=0, mode="FM", pager=True),
        C.Channel(name="PAGER TX SET", rx_hz=153350000, tx_hz=153350000, mode="FM", wide=False, pager=True),
        C.Channel(name="FM WIDE", rx_hz=145500000, tx_hz=145500000, mode="FM", wide=True),
    ]
    if model == "D890UV":
        rics = [C.PagerRic(0, "ZERO", 1, 0), C.PagerRic(2097151, "MAX RIC 12ch", 0xF, 5),
                C.PagerRic(1234567, "Home", 0b1001, 1), C.PagerRic(1600002, "Fire,\"St\" 1", 0b0110, 0)]
        rics += [C.PagerRic(100000 + 8 * k, "GRP %d" % k, 1 << (k % 4), k % 6) for k in range(12)]
        cp.pager = C.PagerSettings("listed", "inverted", rics)
    else:
        cp.pager = C.PagerSettings("all", "normal", [C.PagerRic(8, "D168", 0, 2), C.PagerRic(8, "DUP", 0xF, 1)])
    return cp.normalize()


def pager_vectors(out=OUT):
    put("pager", pager_cp())
    put("pager_d168", pager_cp("D168UV"))
    open(os.path.join(out, "pager_rics.csv"), "w", newline="").write(import_csv.export_rics(pager_cp()))
    open(os.path.join(out, "pager.csv"), "w").write(import_csv.export_csv(pager_cp()))
    # pager settings / pager option edited in the radio (journal 0xE3 / 0xE2 col 1) -> JS decode must equal Python
    from test_journal import pager_journal
    for nm, model, bad in (("pager_journal", "D890UV", False), ("pager_journal_d168", "D168UV", False),
                           ("pager_journal_bad", "D890UV", True)):
        b = pager_journal(model, bad)[1]
        open(os.path.join(out, nm + ".bin"), "wb").write(b)
        open(os.path.join(out, nm + ".decoded.json"), "w").write(C.dumps_json(C.decode(b)))
    # RIC CSV written by hand: letters, "all", yes/no, BOM, CRLF, blank line, extra column -> pager_rics_in.json
    t = ("\ufeffric,name,functions,alert,comment\r\n1234567,Home,AD,yes,x\r\n42,,,,\r\n\r\n"
         "2097151,All call,all,no,\r\n7,\"Comma, name\",0 3,off,\r\n8,tone,-,4,\r\n")
    open(os.path.join(out, "pager_rics_in.csv"), "w", newline="").write(t)
    json.dump([asdict(r) for r in import_csv.read_rics(t)], open(os.path.join(out, "pager_rics_in.json"), "w"), indent=1)


def main():
    os.makedirs(OUT, exist_ok=True)
    theme_vectors()
    m17_vectors()
    pager_vectors()
    s = sample()
    put("sample", s)
    e = C.new_codeplug()
    e.channels = [C.Channel(name="ONLY", rx_hz=145500000, tx_hz=0)]
    put("minimal", e.normalize())
    bad = copy.deepcopy(s)
    bad.channels[0].rx_hz = 300000000
    bad.channels[1].tx_tone = "99.9"
    bad.channels[3].cc, bad.channels[3].slot, bad.channels[3].contact = 16, 2, 99
    bad.channels[5].trunksys = 1
    bad.channels[6].nac, bad.channels[6].wacn = 0x1000, 0
    bad.channels[7].ran = 64
    bad.channels[8].ur = "lower"
    bad.channels[9].dgid = 120
    bad.zones[0].channels += [500, 0]
    bad.trunksys[0].control_channels = []
    bad.trunksys.append(C.TrunkSystem("bad D", "NXDN_D", 0, control_channels=[451000000], rfss=5, site=251))
    bad.settings.dmr_id = 99999999
    bad.settings.callsign = "TOO LONG CALL"
    put("bad", bad)
    # synthetic codeplug (tools/make_synth.py) and its stock CSV sets
    syn = C.load(SYNTH)
    syn.stock.pop("DMRDigitalContactList", None)        # radio encoding leaves the user DB out: keep .json == decode
    put("synth", syn, keep_created=True)
    diff_vector("synth", syn)
    # user database (codeplug section 16, radio encoding only): DMR + NX Digital Contact Lists
    udb = C.load(SYNTH)
    udb.stock["DMRDigitalContactList"] = udb.stock["DMRDigitalContactList"][:20]
    udb.stock["NXDigitalContactList"] = [["1001", "NX1CALL", "Ann", "Longlastname", "", "", "", "", "", ""],
                                         ["70000", "TOOBIG", "x", "", "", "", "", "", "", ""],
                                         ["1002", "NX2", "Cee", "", "", "", "", "", "", ""],
                                         ["1001", "DUP", "", "", "", "", "", "", "", ""]]
    put("userdb", udb, keep_created=True)
    from cps import stock as ST
    stock_set(SYNTH_CSV, "synthstock")
    priv = os.path.isdir(PVEC)
    if priv and os.path.exists(RDT):            # a real D878UV codeplug through the importer
        cp, _ = import_rdt.import_rdt(RDT)
        put("d878", cp, PVEC, keep_created=True)
        diff_vector("d878", cp, PVEC)
    if priv and os.path.exists(os.path.join(PVEC, "stock_csv_d890", "export.LST")):
        stock_set(os.path.join(PVEC, "stock_csv_d890", "export.LST"), "stockcsv", PVEC)
    s2 = sample()
    s2.keys = [C.Key("P25 key 1", "P25_AES256", 1, 0x84, "00112233445566778899AABBCCDDEEFF00112233445566778899AABBCCDDEEFF"),
               C.Key("DMR basic", "DMR_BP", 7, 0, "1234")]
    s2.dstar_rpts = [C.DstarRepeater("Test Rpt B", "XX0RPT B", "XX0RPT G", 145670000, 145070000, True)]
    s2.digi.dstar_dprs, s2.digi.ysf_wiresx_room, s2.digi.dprs_comment = True, 12345, "cfw test"
    s2.trunksys[0].bandplan = [C.BandPlan(1, 851006250, 6250, -45000000, 12500, False, 1), C.BandPlan(2, 762006250, 12500, 30000000, 12500, True, 2)]
    s2.trunksys[0].rfss, s2.trunksys[0].site, s2.trunksys[0].phase2 = 1, 2, True
    s2.trunksys.append(C.TrunkSystem("NX site", "NXDN_C", 5, control_channels=[451000000]))
    s2.trunksys[-1].registration, s2.trunksys[-1].chan_step_hz = True, 6250
    s2.trunksys.append(C.TrunkSystem("NX typeD", "NXDN_D", 0, control_channels=[451000000, 451025000, 451050000], rfss=3, site=7))
    s2.channels.append(C.Channel(name="NX TYPE-D", rx_hz=451050000, tx_hz=456050000, mode="NXDN", trunk=True, tg=5, trunksys=3))
    s2.channels[7].trunksys, s2.channels[7].nxdn_rate, s2.channels[7].vocoder, s2.channels[7].key = 2, 9600, "AMBE+2 EFR", None
    s2.channels[5].key, s2.channels[5].talkaround = 0, True
    s2.channels[9].dgid_tx, s2.channels[9].ysf_mode, s2.channels[9].wiresx = 30, "VW", True
    s2.channels[8].dstar_rpt = 0
    s2.channels[4].talkaround, s2.channels[4].tdma_direct = True, True
    s2.channels[3].key = 1
    s2.channels[0].stock = {"Busy Lock/TX Permit": "Channel Free", "Optional Signal": "DTMF"}
    s2.stock = {"OptionalSetting": ST.default_rows("OptionalSetting"), "PrefabricatedSMS": [["1", "Hello"], ["2", "73"]]}
    ST.set_stock_value(s2, "OptionalSetting", "TOT", "3")
    s2.settings.batt_percent = True
    put("digital", s2)
    from cps import rdt as RD
    # stock .rdt files -> JSON (JS reader == Python reader); private: they hold stock CPS data
    rdts = [(os.path.join(TEMPLATES, "new_v1323.rdt"), "new_v1323.json"), (os.path.join(PVEC, "stock_small_v1323.rdt"),
            "stock_small_v1323.json"), (os.path.join(TEMPLATES, "new_v1292.rdt"), "new_v1292.json"),
            (os.path.join(PVEC, "stock_small_v1292.rdt"), "stock_small_v1292.json")]
    for src, name in rdts:
        if priv and os.path.exists(src):
            open(os.path.join(PVEC, name), "w").write(C.dumps_json(RD.load(src)))
    # built-in blank .rdt files and the synthetic codeplug written on them (no stock template)
    tp = RD.template_path
    RD.template_path = lambda model="D890UV": None
    for model, syn_path in (("D890UV", SYNTH), ("D168UV", SYNTH.replace("synth.d8cp", "synth_d168.d8cp"))):
        ver = RD.LAYOUT[model]["version"].lower()
        open(os.path.join(OUT, "blank_%s.rdt" % ver), "wb").write(RD.blank_rdt(model))
        RD.save(C.load(syn_path), os.path.join(OUT, "synth_%s.rdt" % ver))
    RD.template_path = tp
    ST.use("D890UV")
    # D168UV: synthetic D168 CSV set, the digital vector converted to the D168
    stock_set(SYNTH_CSV_D168, "synthstock_d168")
    if priv and os.path.exists(os.path.join(PVEC, "stock_csv_d168", "export.LST")):
        stock_set(os.path.join(PVEC, "stock_csv_d168", "export.LST"), "stockcsv_d168", PVEC)
    s3 = copy.deepcopy(s2)
    ST.convert_model(s3, "D168UV")
    put("digital_d168", s3)
    small = os.path.join(PVEC, "stock_small_v1292.rdt")
    if priv and os.path.exists(small):           # Bluetooth page values (test_d168.py BT_LABELS)
        from test_d168 import BT_LABELS
        bt = RD.load(small)
        for k, v in BT_LABELS.items():
            ST.set_stock_value(bt, "OptionalSetting", k, ST.choice_value(k, v))
        RD.save(bt, os.path.join(PVEC, "bt_v1292.rdt"))
    ST.use("D890UV")
    chirp = ("Location,Name,Frequency,Duplex,Offset,Tone,rToneFreq,cToneFreq,DtcsCode,DtcsPolarity,Mode,TStep,Skip\n"
             "0,RPT 1,146.970000,-,0.600000,Tone,103.5,88.5,023,NN,FM,5.00,\n"
             "1,TSQ,446.500000,,0.000000,TSQL,88.5,123.0,023,NN,NFM,5.00,S\n"
             "2,DCS,147.000000,+,0.600000,DTCS,88.5,88.5,754,NR,FM,5.00,\n"
             "3,AIR,121.500000,,0.000000,,88.5,88.5,023,NN,AM,5.00,\n")
    open(os.path.join(OUT, "chirp.csv"), "w").write(chirp)
    open(os.path.join(OUT, "sample.csv"), "w").write(import_csv.export_csv(s))
    for nm in ("chirp", "sample", "m17", "pager"):
        p = os.path.join(OUT, nm + ".csv")
        cp, _ = import_csv.import_csv(p)
        cp.created = 1763600000
        open(os.path.join(OUT, nm + ".csv.d8cp"), "wb").write(C.encode(cp))
    print("vectors in", OUT, sorted(os.listdir(OUT)))
    if priv:
        print("private vectors in", PVEC)
    support_vector()
    dialog_vectors()


def dialog_vectors():
    """tests/vectors/dialogs_*: a synthetic codeplug with the .rdt-only dialogs filled in: .d8cp (radio), .rdt (built-in blank), rows"""
    from cps import rdt as RD, stock as ST
    from dialog_sample import sample as dsample
    old = RD.template_path
    RD.template_path = lambda model="D890UV": None
    for model, ver in (("D890UV", "v1323"), ("D168UV", "v1292")):
        cp = dsample(model)
        cp.created = 1763600000
        open(os.path.join(OUT, "dialogs_%s.d8cp" % ver), "wb").write(C.encode(cp, for_radio=True))
        json.dump({n: cp.stock[n] for n in ST.DIALOGS if cp.stock.get(n)}, open(os.path.join(OUT, "dialogs_%s.json" % ver), "w"), indent=1)
        RD.save(cp, os.path.join(OUT, "dialogs_%s.rdt" % ver))
    RD.template_path = old
    ST.use("D890UV")


def mixed_support_map():
    """schema/cfw_support.json with some keys flipped: a used / stored / n/a mix (Python == JS test of the GUI rules)"""
    from cps import support as SU
    d = copy.deepcopy(SU.data())
    d["sections"]["AMAir"]["D890UV"] = "used"
    d["sections"]["FM"]["D168UV"] = "n/a"
    d["keys"]["OptionalSetting"] = {"Beep": {"D890UV": "used", "D168UV": "used"}, "TOT": {"D890UV": "used"},
                                    "Start_Char": {"D168UV": "n/a"}}
    d["keys"]["Channel"]["Squelch Mode"] = {"D890UV": "used", "D168UV": "used"}
    d["keys"]["Channel"]["Reverse"] = {"D890UV": "n/a", "D168UV": "stored"}
    d["keys"]["APRS"] = {c: {"D890UV": "used", "D168UV": "used"} for c in ST_cols("APRS")}
    return d


def ST_cols(t):
    from cps import stock as ST
    return ST.TABLES[t]["columns"]


def support_vector():
    """tests/vectors/cfw_support_view.json: what the GUIs show / hide per model (cps/support.py view == web/js/support.js)"""
    from cps import stock as ST, support as SU
    real = SU.data()
    ST.use("D890UV")
    mixed = mixed_support_map()
    views = {}
    for name, d in (("real", real), ("mixed", mixed)):
        SU.set_data(d)
        views[name] = {m: SU.view(m, ST.use(m)) for m in ST.MODELS}
    SU.set_data(real)
    ST.use("D890UV")
    json.dump({"mixed_map": mixed, "views": views}, open(os.path.join(OUT, "cfw_support_view.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
