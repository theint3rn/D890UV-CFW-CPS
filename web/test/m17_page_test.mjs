// Headless check of the web CPS M17 options (Chromium over CDP, no npm packages, own throwaway profile, no window).
//   node web/test/m17_page_test.mjs [--chromium /usr/bin/chromium] [--shots DIR]
// For each radio model: M17 settings on the "D-STAR / YSF / M17 / Registration" page (source, META text, station, RX
// options) -> cp.m17 and codeplug section 18; channel editor: an M17 channel set to Codec 2 1600 -> CHEXT vocoder 10;
// back to defaults -> no section 18; no script errors. Screenshots: screens/web_m17_<model>.png.
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { readFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, extname } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url)), WEB = join(HERE, "..");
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
  for (let k = 0; k < 50; k++) { const r = await ev("!!(window.cps && document.querySelector('button[data-page=digi]'))"); if (r.result?.value) break; await sleep(200); }
  const r = await ev(`(async () => {
    const C = await import("./js/codeplug.js");
    const out = {}, sec = (b, id) => { const v = new DataView(b.buffer, b.byteOffset); const n = v.getUint16(16, true);
      for (let i = 0; i < n; i++) { const o = 32 + 16 * i; if (v.getUint16(o, true) === id) return b.slice(v.getUint32(o + 8, true), v.getUint32(o + 8, true) + v.getUint16(o + 2, true) * v.getUint32(o + 4, true)); } return null; };
    const st = window.cps.st;
    // channel editor: first channel -> M17, Codec 2 1600
    document.querySelector("button[data-page=channels]").click();
    document.querySelector("#chTable tbody tr, table tbody tr").click();
    const f = document.querySelector("#chForm");
    f.elements.mode.value = "M17"; f.elements.mode.dispatchEvent(new Event("change"));
    out.vocOpts = [...document.querySelector("#chForm").elements.vocoder.options].map((o) => o.value);
    document.querySelector("#chForm").elements.vocoder.value = "Codec 2 1600";
    document.querySelector("#chForm").elements.m17_can.value = "5";
    document.querySelector("#chApply").click();
    out.ch = { mode: st.cp.channels[0].mode, vocoder: st.cp.channels[0].vocoder, can: st.cp.channels[0].m17_can };
    // digital page: M17 settings
    document.querySelector("button[data-page=digi]").click();
    const d = document.querySelector("#digiForm");
    d.elements.m17_src.value = "n0call/p"; d.elements.m17_meta.value = "text"; d.elements.m17_text.value = "Hello from the web CPS";
    d.elements.m17_station.value = "mobile"; d.elements.m17_rx_any_can.checked = true;
    d.querySelector("button[type=submit]").click();
    out.m17 = JSON.parse(JSON.stringify(st.cp.m17 || null));
    const b = C.encode(st.cp), rec = sec(b, 18), cx = sec(b, 11);
    out.rec = rec ? [...rec] : null; out.cx = cx ? [...cx.slice(0, 3)] : null;
    out.round = JSON.stringify(C.decode(b).m17) === JSON.stringify(st.cp.m17);
    out.issues = C.validate(st.cp).filter((i) => i.where === "m17").length;
    // back to defaults -> no section 18
    const d2 = document.querySelector("#digiForm");
    d2.elements.m17_src.value = ""; d2.elements.m17_meta.value = "off"; d2.elements.m17_text.value = ""; d2.elements.m17_station.value = "handheld";
    d2.elements.m17_rx_any_can.checked = false; d2.querySelector("button[type=submit]").click();
    out.cleared = st.cp.m17 === undefined && sec(C.encode(st.cp), 18) === null;
    // the screenshot shows the set values again
    d2.elements.m17_src.value = "N0CALL/P"; d2.elements.m17_meta.value = "text"; d2.elements.m17_text.value = "Hello from the web CPS";
    d2.querySelector("button[type=submit]").click();
    return out;
  })()`);
  const o = r.result?.value || {};
  if (!r.result?.value) console.log(JSON.stringify(r).slice(0, 800));
  ok(JSON.stringify(o.vocOpts) === JSON.stringify(["auto", "Codec 2 3200", "Codec 2 1600"]), `${model}: M17 channel vocoder choices`, JSON.stringify(o.vocOpts));
  ok(o.ch && o.ch.mode === "M17" && o.ch.vocoder === "Codec 2 1600" && o.ch.can === 5, `${model}: channel set to M17 / Codec 2 1600`, JSON.stringify(o.ch));
  ok(o.m17 && o.m17.src === "N0CALL/P" && o.m17.meta === "text" && o.m17.station === "mobile" && o.m17.rx_any_can === true && !o.m17.rx_hide_text,
     `${model}: M17 settings stored`, JSON.stringify(o.m17));
  const want = [...new TextEncoder().encode("N0CALL/P"), 0, 1, 2, 1, ...new TextEncoder().encode("Hello from the web CPS")];
  ok(o.rec && o.rec.length === 64 && want.every((x, i) => o.rec[i] === x) && o.rec.slice(want.length).every((x) => x === 0), `${model}: section 18 bytes`);
  ok(o.cx && o.cx[2] === 10, `${model}: CHEXT vocoder byte 10 (Codec 2 1600)`, JSON.stringify(o.cx));
  ok(o.round === true && o.issues === 0, `${model}: section 18 round trip, no validation issues`);
  ok(o.cleared === true, `${model}: defaults -> no section 18`);
  ok(errors.length === 0, `${model}: no script errors`, errors.join(" | "));
  const shot = await call("Page.captureScreenshot", { format: "png" }, sessionId);
  writeFileSync(join(shots, `web_m17_${model.toLowerCase()}.png`), Buffer.from(shot.result.data, "base64"));
  await call("Target.closeTarget", { targetId });
}
await call("Browser.close");
setTimeout(() => { chrome.kill(); server.close(); rmSync(prof, { recursive: true, force: true }); console.log(`RESULT: ${fail ? "FAIL" : "PASS"} (${pass}/${pass + fail})`); process.exit(fail ? 1 : 0); }, 800);
