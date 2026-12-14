// Headless check of the web CPS POCSAG pager page (Chromium over CDP, no npm packages, own throwaway profile, no window).
//   node web/test/pager_page_test.mjs [--chromium /usr/bin/chromium] [--shots DIR]
// For each radio model: channel editor "Pager channel" on an FM channel -> pager + 25 kHz, CHEXT flags b3, TX warning;
// Pager page: show / polarity, RIC add / edit (range check) / move / delete, RIC CSV import (tests/vectors/pager_rics.csv)
// -> cp.pager and codeplug section 19 bytes; 17th RIC refused; back to defaults -> no section 19; no script errors.
// Screenshots: screens/web_pager_<model>.png.
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { readFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, extname } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url)), WEB = join(HERE, "..");
const RICS = readFileSync(join(WEB, "..", "tests", "vectors", "pager_rics.csv"), "utf8");
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const shots = arg("--shots", join(WEB, "..", "screens"));
mkdirSync(shots, { recursive: true });
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };
const server = createServer((req, res) => {
  const p = join(WEB, decodeURIComponent(req.url.split("?")[0]).replace(/\/$/, "/index.html"));
  if (!p.startsWith(WEB) || !existsSync(p)) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": types[extname(p)] || "application/octet-stream" }); res.end(readFileSync(p));
}).listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const base = `http://127.0.0.1:${server.address().port}/`;

const prof = mkdtempSync(join(tmpdir(), "cfwcps-"));
const chrome = spawn(arg("--chromium", "/usr/bin/chromium"), ["--headless=new", "--no-first-run", "--disable-gpu", "--remote-debugging-port=0",
  `--user-data-dir=${prof}`, "--window-size=1400,1000", "about:blank"], { stdio: ["ignore", "ignore", "pipe"], env: { ...process.env, DISPLAY: "", WAYLAND_DISPLAY: "" } });
const ep = await new Promise((r, j) => { let b = ""; chrome.stderr.on("data", (d) => { b += d; const m = b.match(/ws:\/\/\S+/); if (m) r(m[0]); }); setTimeout(() => j(new Error("no devtools " + b.slice(-300))), 20000); });
const ws = new WebSocket(ep);
await new Promise((r) => { ws.onopen = r; });
let id = 0;
const pend = new Map(), listeners = [];
ws.onmessage = (m) => { const o = JSON.parse(m.data); if (o.id) { pend.get(o.id)?.(o); pend.delete(o.id); } else listeners.forEach((f) => f(o)); };
const call = (method, params = {}, sessionId) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params, sessionId })); });

let pass = 0, fail = 0;
const ok = (c, m, x = "") => { console.log(`${c ? "PASS" : "FAIL"} ${m} ${x}`); if (c) pass++; else fail++; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

for (const model of ["D890UV", "D168UV"]) {
  const { result: { targetId } } = await call("Target.createTarget", { url: "about:blank" });
  const { result: { sessionId } } = await call("Target.attachToTarget", { targetId, flatten: true });
  const errors = [];
  listeners.push((o) => { if (o.sessionId === sessionId && o.method === "Runtime.exceptionThrown") errors.push(o.params.exceptionDetails.exception?.description || o.params.exceptionDetails.text); });
  await call("Runtime.enable", {}, sessionId);
  await call("Page.enable", {}, sessionId);
  await call("Emulation.setDeviceMetricsOverride", { width: 1400, height: 1000, deviceScaleFactor: 1, mobile: false }, sessionId);
  await call("Page.navigate", { url: `${base}?model=${model}` }, sessionId);
  const ev = async (expr) => (await call("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }, sessionId)).result;
  for (let k = 0; k < 50; k++) { const r = await ev("!!(window.cps && document.querySelector('button[data-page=pager]'))"); if (r.result?.value) break; await sleep(200); }
  const r = await ev(`(async () => {
    const C = await import("./js/codeplug.js");
    const out = {}, sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const sec = (b, id) => { const v = new DataView(b.buffer, b.byteOffset); const n = v.getUint16(16, true);
      for (let i = 0; i < n; i++) { const o = 32 + 16 * i; if (v.getUint16(o, true) === id) return b.slice(v.getUint32(o + 8, true), v.getUint32(o + 8, true) + v.getUint16(o + 2, true) * v.getUint32(o + 4, true)); } return null; };
    const st = window.cps.st;
    window.confirm = () => false;                   // RIC import: replace the list
    // channel editor: first channel (FM, narrow) -> pager channel
    document.querySelector("button[data-page=channels]").click();
    document.querySelector("#chTable tbody tr").click();
    let f = document.querySelector("#chForm");
    f.elements.mode.value = "FM"; f.elements.mode.dispatchEvent(new Event("change"));
    f = document.querySelector("#chForm");
    f.elements.wide.checked = false; f.elements.pager.checked = true;
    document.querySelector("#chApply").click();
    const c0 = st.cp.channels[0];
    out.ch = { pager: c0.pager, wide: c0.wide, detail: document.querySelector("#chTable tbody tr").children[5].textContent };
    f = document.querySelector("#chForm");
    out.chUi = { wideLocked: f.elements.wide.disabled && f.elements.wide.checked, tx: c0.tx_hz, msg: document.querySelector("#chMsg").textContent };
    f.elements.pager.checked = false; f.elements.pager.dispatchEvent(new Event("change"));
    out.chUi.unlocked = !f.elements.wide.disabled;
    f.elements.pager.checked = true; f.elements.pager.dispatchEvent(new Event("change"));
    // validate(): duplicate RIC, all-zero codeword
    out.vw = C.validate(Object.assign({}, st.cp, { pager: { show: "all", polarity: "auto", rics: [Object.assign(C.ricDefaults(), { ric: 3, funcs: 1 }), Object.assign(C.ricDefaults(), { ric: 3, funcs: 1 })] } }))
      .filter((i) => i.where.startsWith("pager")).map((i) => i.msg);
    const cx = sec(C.encode(st.cp), 11);
    out.cx = cx ? [...cx.slice(0, 4)] : null;
    // pager page
    document.querySelector("button[data-page=pager]").click();
    const pg = document.querySelector("#pgForm");
    pg.elements.show.value = "listed"; pg.elements.polarity.value = "inverted"; pg.querySelector("button[type=submit]").click();
    out.top = { show: st.cp.pager?.show, polarity: st.cp.pager?.polarity };
    out.warnListed = [...document.querySelectorAll("#t-pager .issues li")].map((li) => li.textContent);
    document.querySelector("#ricAdd").click();
    let e = document.querySelector("#ricForm");
    e.elements.ric.value = "2097152"; e.elements.name.value = "TOO BIG"; e.querySelector("button[type=submit]").click();
    out.badMsg = document.querySelector("#pgMsg").textContent;
    out.badKept = st.cp.pager.rics[0].ric;
    e = document.querySelector("#ricForm");
    e.elements.ric.value = "1234567"; e.elements.name.value = "Home"; e.elements.f0.checked = true; e.elements.f1.checked = false;
    e.elements.f2.checked = false; e.elements.f3.checked = true; e.elements.alert.value = "3"; e.querySelector("button[type=submit]").click();
    document.querySelector("#ricAdd").click();
    e = document.querySelector("#ricForm");
    e.elements.ric.value = "8"; e.elements.name.value = "SECOND"; e.elements.alert.value = "0"; e.querySelector("button[type=submit]").click();
    [...document.querySelectorAll("#ricTable tbody tr")][1].click();
    [...document.querySelectorAll("#t-pager .tools button")].find((b) => b.textContent === "Up").click();
    out.order = st.cp.pager.rics.map((x) => x.ric);
    out.rows = [...document.querySelectorAll("#ricTable tbody tr")].map((tr) => [...tr.children].map((td) => td.textContent).join("|"));
    out.chanText = document.querySelector("#t-pager").textContent.includes("1 ");
    let b = C.encode(st.cp), rec = sec(b, 19);
    out.rec = rec ? [...rec.slice(0, 48)] : null; out.recLen = rec ? rec.length : 0;
    out.round = JSON.stringify(C.decode(b).pager) === JSON.stringify(st.cp.pager);
    // delete the first, then CSV import (16 RICs, replaces the list)
    [...document.querySelectorAll("#ricTable tbody tr")][0].click();
    document.querySelector("#ricDel").click();
    out.afterDel = st.cp.pager.rics.map((x) => x.ric);
    const inp = document.querySelector("#t-pager input[type=file]"), dt = new DataTransfer();
    dt.items.add(new File([${JSON.stringify(RICS)}], "rics.csv", { type: "text/csv" }));
    inp.files = dt.files; inp.dispatchEvent(new Event("change"));
    for (let k = 0; k < 50 && st.cp.pager.rics.length !== 16; k++) await sleep(50);
    out.imported = st.cp.pager.rics.length;
    out.importedCsv = (await import("./js/importers.js")).exportRics(st.cp) === ${JSON.stringify(RICS)};
    document.querySelector("#ricAdd").click();
    out.max = st.cp.pager.rics.length; out.maxMsg = document.querySelector("#pgMsg").textContent;
    b = C.encode(st.cp); rec = sec(b, 19);
    out.rec16 = rec ? [rec[0], rec[1], rec[2], rec[3]] : null;
    out.issues = C.validate(st.cp).filter((i) => i.where.startsWith("pager")).map((i) => i.msg);
    out.txWarn = C.validate(st.cp).some((i) => i.msg.startsWith("pager channel is RX only"));
    // back to defaults -> no section 19
    const saved = JSON.parse(JSON.stringify(st.cp.pager));
    while (st.cp.pager && st.cp.pager.rics.length) { document.querySelector("#ricTable tbody tr").click(); document.querySelector("#ricDel").click(); }
    const pg2 = document.querySelector("#pgForm");
    pg2.elements.show.value = "all"; pg2.elements.polarity.value = "auto"; pg2.querySelector("button[type=submit]").click();
    out.cleared = st.cp.pager === undefined && sec(C.encode(st.cp), 19) === null;
    st.cp.pager = saved; document.querySelector("button[data-page=pager]").click();   // screenshot with the list
    return out;
  })()`);
  const o = r.result?.value || {};
  if (!r.result?.value) console.log(JSON.stringify(r).slice(0, 800));
  ok(o.ch && o.ch.pager === true && o.ch.wide === true && o.ch.detail.startsWith("PAGER"), `${model}: channel option pager -> 25 kHz, list shows PAGER`, JSON.stringify(o.ch));
  ok(o.chUi && o.chUi.wideLocked && o.chUi.unlocked && (o.chUi.tx ? /warning: pager channel is RX only/.test(o.chUi.msg) : true),
    `${model}: editor locks 25 kHz on a pager channel, shows the TX warning`, JSON.stringify(o.chUi));
  ok((o.vw || []).some((m) => /listed twice/.test(m)) && (o.vw || []).some((m) => /all-zero codeword/.test(m)), `${model}: duplicate RIC + RIC 0..7 function A warnings`, JSON.stringify(o.vw));
  ok(o.cx && o.cx[0] === 0 && o.cx[3] === 8, `${model}: CHEXT flags b3`, JSON.stringify(o.cx));
  ok(o.top && o.top.show === "listed" && o.top.polarity === "inverted", `${model}: show / polarity stored`, JSON.stringify(o.top));
  ok((o.warnListed || []).some((t) => t.includes("no RIC is listed")), `${model}: warning: listed only without RICs`);
  ok(/invalid: RIC '2097152'/.test(o.badMsg || "") && o.badKept === 0, `${model}: RIC 2097152 refused`, o.badMsg);
  ok(JSON.stringify(o.order) === "[8,1234567]", `${model}: add / edit / move up`, JSON.stringify(o.order));
  ok(JSON.stringify(o.rows) === JSON.stringify(["1|8|SECOND|all|off", "2|1234567|Home|AD|tone 3"]), `${model}: RIC table`, JSON.stringify(o.rows));
  const want = [1, 1, 2, 2, 0, 0, 0, 0, 8, 0, 0, 0, 0xf, 0, ...new TextEncoder().encode("SECOND"), 0, 0, 0, 0, 0, 0, 0, 0,
    0x87, 0xd6, 0x12, 0, 9, 3, ...new TextEncoder().encode("Home"), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
  ok(o.recLen === 328 && JSON.stringify(o.rec) === JSON.stringify(want), `${model}: section 19 bytes`, JSON.stringify(o.rec));
  ok(o.round === true, `${model}: section 19 round trip`);
  ok(JSON.stringify(o.afterDel) === "[1234567]", `${model}: delete`, JSON.stringify(o.afterDel));
  ok(o.imported === 16 && o.importedCsv === true, `${model}: RIC CSV import (16, export identical)`, String(o.imported));
  ok(o.max === 16 && /at most 16/.test(o.maxMsg || ""), `${model}: 17th RIC refused`, o.maxMsg);
  ok(JSON.stringify(o.rec16) === "[1,1,2,16]", `${model}: section 19 header with 16 RICs`, JSON.stringify(o.rec16));
  ok(o.issues && JSON.stringify(o.issues) === JSON.stringify(["RIC 0 function A (0) is the all-zero codeword: never received"]) && o.txWarn === true,
    `${model}: only the RIC 0 / function A warning (vector edge case); TX-on-pager-channel warning`, JSON.stringify(o.issues));
  ok(o.cleared === true, `${model}: defaults -> no section 19`);
  ok(errors.length === 0, `${model}: no script errors`, errors.join(" | "));
  await sleep(300);
  const shot = await call("Page.captureScreenshot", { format: "png" }, sessionId);
  writeFileSync(join(shots, `web_pager_${model.toLowerCase()}.png`), Buffer.from(shot.result.data, "base64"));
  await ev(`(() => { document.querySelector("button[data-page=channels]").click(); document.querySelector("#chTable tbody tr").click(); })()`);
  await sleep(300);
  const shot2 = await call("Page.captureScreenshot", { format: "png" }, sessionId);
  writeFileSync(join(shots, `web_pager_channel_${model.toLowerCase()}.png`), Buffer.from(shot2.result.data, "base64"));
  await call("Target.closeTarget", { targetId });
}
await call("Browser.close");
setTimeout(() => { chrome.kill(); server.close(); rmSync(prof, { recursive: true, force: true }); console.log(`RESULT: ${fail ? "FAIL" : "PASS"} (${pass}/${pass + fail})`); process.exit(fail ? 1 : 0); }, 800);
