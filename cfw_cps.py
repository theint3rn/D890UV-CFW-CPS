#!/usr/bin/env python3
"""cfw_cps: codeplug command line tool for the D890UV and D168UV custom firmware (cfw). The editor is the web CPS (web/).

  cfw_cps.py read PORT -o radio.d8cp            read the radio (.d8cp binary, .json, .yaml)
  cfw_cps.py write PORT FILE [--yes]            validate, show diff, write, verify (codeplug only)
  cfw_cps.py new -o OUT [--model D168UV]        new codeplug for a radio model (D890UV default, D168UV)
  cfw_cps.py import SRC -o OUT [--model M]      .rdt (stock D890UV / D168UV / D878UV CPS), stock CSV set (.LST),
                                                CHIRP/cfw .csv, D890UV image -> cfw codeplug (--model: convert)
  cfw_cps.py export FILE -o OUT [--model M]     convert (.d8cp / .json / .yaml / .csv / .LST stock CSV set / .rdt / .html)
  cfw_cps.py validate FILE                      errors + warnings, exit 1 on errors
  cfw_cps.py diff A B                           what would change
  cfw_cps.py info PORT                          identify + info block
  cfw_cps.py show FILE                          summary
  cfw_cps.py theme --base #RRGGBB [--dark|--light] [--set ROLE=#RRGGBB ...] [--out T.json] [--codeplug CP --select S]
                                                colour theme: palette (RGB565 + how the panel shows it), contrast fixes
                                                and warnings; --codeplug writes it into a codeplug file (section 17)
  cfw_cps.py pager FILE [--show all|listed] [--polarity auto|normal|inverted] [--import RICS.csv [--append]]
                    [--export RICS.csv] [--clear] [--add RIC[,NAME[,FUNCS[,ALERT]]]] [--remove RIC]
                    [--channel-on N] [--channel-off N]   POCSAG pager settings, RIC list (section 19) and pager
                                                channels (FM, RX only, 25 kHz); no option = list them
An .rdt that was not opened from one is written on the built-in blank file, or on --rdt-template FILE (README).
PORT: tcp:localhost:3470 (emulator) or /dev/ttyUSB0 (cable; writes need --allow-hardware + the owner's OK).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cps import codeplug as C, validate as V, diff as D, ops, link  # noqa: E402


def _save(cp, out):
    if out.lower().endswith((".html", ".txt")):
        from cps import report
        open(out, "w").write(report.html(cp) if out.lower().endswith(".html") else report.text(cp))
    elif out.lower().endswith(".csv"):
        from cps import import_csv
        open(out, "w").write(import_csv.export_csv(cp))
    else:
        C.save(cp, out)
    print("wrote %s" % out)


def show(cp):
    s = cp.settings
    print("radio model: %s" % cp.model)
    print("settings: callsign %s, DMR ID %d, step %d Hz, radio name %r" % (s.callsign, s.dmr_id, s.step_hz, s.radio_name))
    from collections import Counter
    print("channels: %d (%s)" % (len(cp.channels), ", ".join("%s %d" % kv for kv in Counter(c.mode for c in cp.channels).items())))
    print("zones %d, scan lists %d, contacts %d, TG lists %d, trunk systems %d; %d bytes encoded" % (
        len(cp.zones), len(cp.scanlists), len(cp.contacts), len(cp.tglists), len(cp.trunksys), len(C.encode(cp))))
    for i, c in enumerate(cp.channels[:12]):
        print("  %4d %-16s %10.5f %10.5f %-5s" % (i + 1, c.name, c.rx_hz / 1e6, c.tx_hz / 1e6, c.mode))
    if len(cp.channels) > 12:
        print("  ...")
    if cp.pager != C.PagerSettings() or any(c.pager for c in cp.channels):
        print("pager: show %s, polarity %s, %d RIC(s), %d pager channel(s)" % (
            cp.pager.show, cp.pager.polarity, len(cp.pager.rics), sum(c.pager for c in cp.channels)))


def pager_cmd(args):
    from cps import import_csv
    cp = C.load(args.file)
    changed = False
    if args.clear:
        cp.pager, changed = C.PagerSettings(), True
    if args.show:
        cp.pager.show, changed = args.show, True
    if args.polarity:
        cp.pager.polarity, changed = args.polarity, True
    if args.import_csv:
        rics = import_csv.read_rics(open(args.import_csv, encoding="utf-8-sig", newline="").read())
        cp.pager.rics = (cp.pager.rics if args.append else []) + rics
        changed = True
        print("%d RIC(s) read from %s" % (len(rics), args.import_csv))
    for spec in args.add or []:                 # "RIC[,name[,functions[,alert]]]", same values as a RIC CSV row
        rics = import_csv.read_rics("ric,name,functions,alert\n" + spec + "\n")
        if len(rics) != 1:
            raise import_csv.CsvError("--add %r: expected RIC[,name[,functions[,alert]]]" % spec)
        cp.pager.rics.append(rics[0])
        changed = True
    for ric in args.remove or []:
        n = len(cp.pager.rics)
        cp.pager.rics = [r for r in cp.pager.rics if r.ric != ric]
        if len(cp.pager.rics) == n:
            print("RIC %d is not listed" % ric)
            return 1
        changed = True
    for on, nums in ((True, args.channel_on or []), (False, args.channel_off or [])):
        for n in nums:                          # 1-based channel number, as in the channel list
            if not 1 <= n <= len(cp.channels):
                print("no channel %d (1..%d)" % (n, len(cp.channels)))
                return 1
            c = cp.channels[n - 1]
            if on and c.mode != "FM":
                print("channel %d %s is %s: pager channels are FM" % (n, c.name, c.mode))
                return 1
            c.pager = on
            cp.channels[n - 1] = C.normalize_channel(c)    # pager -> 25 kHz
            changed = True
    pch = {"ch %d" % (i + 1) for i, c in enumerate(cp.channels) if c.pager}
    iss = [i for i in V.validate(cp) if i.where.startswith("pager") or " ".join(i.where.split(" ")[:2]) in pch]
    for i in iss:
        print(i)
    if changed:
        if V.errors(iss):
            print("not saved (errors)")
            return 1
        C.save(cp, args.file)
        print("wrote %s" % args.file)
    if args.export:
        open(args.export, "w", newline="").write(import_csv.export_rics(cp))
        print("wrote %s (%d RICs)" % (args.export, len(cp.pager.rics)))
    if not changed and not args.export:
        p = cp.pager
        print("show %s, polarity %s, %d RIC(s)" % (p.show, p.polarity, len(p.rics)))
        for k, r in enumerate(p.rics):
            fn = "all" if r.funcs in (0, 15) else "".join("ABCD"[n] for n in range(4) if r.funcs >> n & 1)
            print("  %2d %7d %-12s functions %-4s alert %s" % (k + 1, r.ric, r.name, fn, "tone %d" % r.alert if r.alert else "off"))
        for i, c in enumerate(cp.channels):
            if c.pager:
                print("  pager channel %d %s %.5f MHz" % (i + 1, c.name, c.rx_hz / 1e6))
    return 0


def theme_cmd(args):
    from cps import theme as T
    import json
    ov = {}
    for kv in args.set:
        k, _, v = kv.partition("=")
        ov[k.strip()] = v.strip()
    th = C.Theme(args.base, bool(args.light), args.select, ov).normalize()
    cols, warns = th.colors()
    print("theme %s %s (%d roles); RGB565, panel colour after RGB565:" % (th.base, "light" if th.light else "dark", T.N))
    for (n, shown, h), c in zip(T.preview_rows(cols), cols):
        print("  %-12s %s  %s%s" % (n, h, shown, "  (manual)" if n in th.overrides else ""))
    for w in warns:
        print("warning: %s" % w)
    if args.out:
        json.dump({"base": th.base, "light": th.light, "select": th.select, "overrides": th.overrides,
                   "colors": ["%04X" % c for c in cols], "shown": [r[1] for r in T.preview_rows(cols)],
                   "roles": T.NAMES, "warnings": warns}, open(args.out, "w"), indent=1)
        print("wrote %s" % args.out)
    if args.codeplug:
        cp = C.load(args.codeplug)
        cp.theme = th
        C.save(cp, args.codeplug)
        print("theme stored in %s (section 17, select %s)" % (args.codeplug, th.select))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("read"); a.add_argument("port"); a.add_argument("-o", "--out", required=True)
    a = sub.add_parser("write"); a.add_argument("port"); a.add_argument("file")
    a.add_argument("--yes", action="store_true", help="do not ask after showing the diff")
    a.add_argument("--allow-hardware", action="store_true", help="allow writing over a real serial port (owner OK only)")
    a.add_argument("--no-verify", action="store_true")
    models = list(C.MODELS)
    a = sub.add_parser("new"); a.add_argument("-o", "--out", required=True); a.add_argument("--model", default="D890UV", choices=models)
    a = sub.add_parser("import"); a.add_argument("src"); a.add_argument("-o", "--out", required=True)
    a.add_argument("--digital-as", default="DMR", choices=C.MODES[1:], help="mode for digital .rdt channels")
    a.add_argument("--model", choices=models, help="radio model of the result (default: the source's)")
    a = sub.add_parser("export"); a.add_argument("file"); a.add_argument("-o", "--out", required=True)
    a.add_argument("--model", choices=models, help="convert to this radio model")
    a = sub.add_parser("validate"); a.add_argument("file"); a.add_argument("-q", "--quiet", action="store_true")
    a = sub.add_parser("diff"); a.add_argument("a"); a.add_argument("b")
    a = sub.add_parser("info"); a.add_argument("port")
    a = sub.add_parser("show"); a.add_argument("file")
    a = sub.add_parser("theme"); a.add_argument("--base", required=True, help="#RRGGBB")
    g = a.add_mutually_exclusive_group(); g.add_argument("--dark", action="store_true"); g.add_argument("--light", action="store_true")
    a.add_argument("--set", action="append", default=[], metavar="ROLE=#RRGGBB", help="manual colour for one role")
    a.add_argument("--out", help="write the palette as JSON")
    a.add_argument("--codeplug", help="store the theme in this codeplug file (.d8cp / .json / .yaml)")
    a.add_argument("--select", default="custom", help="theme the radio uses after the write: custom, default, dark, light, contrast")
    a = sub.add_parser("pager"); a.add_argument("file")
    a.add_argument("--show", choices=C.PAGER_SHOW, help="all messages, or only those to the listed RICs")
    a.add_argument("--polarity", choices=C.PAGER_POLARITY)
    a.add_argument("--import", dest="import_csv", metavar="RICS.csv", help="RIC list (ric,name,functions,alert)")
    a.add_argument("--append", action="store_true", help="add the imported RICs to the list instead of replacing it")
    a.add_argument("--export", metavar="RICS.csv", help="write the RIC list as CSV")
    a.add_argument("--clear", action="store_true", help="back to the defaults (show all, auto, no RICs)")
    a.add_argument("--add", action="append", metavar="RIC[,NAME[,FUNCS[,ALERT]]]",
                   help="add one RIC (FUNCS digits 0-3 or A-D, empty = all; ALERT 0 off, 1..5 tone, default 1)")
    a.add_argument("--remove", action="append", type=int, metavar="RIC", help="remove a listed RIC")
    a.add_argument("--channel-on", action="append", type=int, metavar="N", help="make FM channel N a pager channel")
    a.add_argument("--channel-off", action="append", type=int, metavar="N", help="channel N back to a normal FM channel")
    for p in sub.choices.values():
        p.add_argument("--timeout", type=float, default=5.0)
        p.add_argument("--rdt-template", action="append", default=[], metavar="FILE",
                       help="stock CPS new file (File > New, saved) used to write .rdt files; once per model")
    args = ap.parse_args(argv)
    if args.rdt_template:
        from cps import rdt
        for t in args.rdt_template:
            rdt.set_template(t)

    try:
        if args.cmd == "read":
            cp, raw, inf = ops.read_radio(args.port, timeout=args.timeout)
            if cp is None:
                print("radio holds no cfw codeplug; nothing saved")
                return 2
            if args.out.lower().endswith(".d8cp"):
                open(args.out, "wb").write(raw)          # exact bytes from the radio
                print("wrote %s (%d bytes, raw)" % (args.out, len(raw)))
            else:
                _save(cp, args.out)
        elif args.cmd == "write":
            cp = C.load(args.file)

            def confirm(lines):
                if args.yes:
                    return True
                return input("write this to the radio? [y/N] ").strip().lower() == "y"
            r = ops.write_radio(args.port, cp, allow_hardware=args.allow_hardware, confirm=confirm,
                                verify=not args.no_verify, timeout=args.timeout)
            return 0 if r is not None else 1
        elif args.cmd == "new":
            _save(C.new_codeplug(args.model), args.out)
        elif args.cmd == "import":
            cp, rep = ops.import_any(args.src, args.digital_as, args.model)
            for l in rep:
                print(l)
            iss = V.validate(cp)
            for i in iss[:30]:
                print(i)
            _save(cp, args.out)
            return 1 if V.errors(iss) else 0
        elif args.cmd == "export":
            cp = C.load(args.file)
            if args.model and args.model != cp.model:
                from cps import stock
                stock.convert_model(cp, args.model)
                print("converted to the %s" % args.model)
            _save(cp, args.out)
        elif args.cmd == "validate":
            iss = V.validate(C.load(args.file))
            for i in iss:
                if not args.quiet or i.level == "error":
                    print(i)
            e = len(V.errors(iss))
            print("%d error(s), %d warning(s)" % (e, len(iss) - e))
            return 1 if e else 0
        elif args.cmd == "diff":
            a, b = C.load(args.a), C.load(args.b)
            print(D.summary(a, b))
            for l in D.diff(a, b):
                print(l)
        elif args.cmd == "info":
            def fn(r):
                inf = r.info()
                r.end()
                return inf
            inf = link.with_radio(args.port, fn, timeout=args.timeout)
            for k, v in inf.items():
                print("%-16s %s" % (k, hex(v) if k in ("base", "size", "crc") else v))
        elif args.cmd == "show":
            show(C.load(args.file))
        elif args.cmd == "theme":
            return theme_cmd(args)
        elif args.cmd == "pager":
            return pager_cmd(args)
    except (C.CodeplugError, link.LinkError, OSError, ValueError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
