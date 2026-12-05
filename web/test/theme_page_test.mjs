// Headless check of the web CPS "Colour Theme" page (Chromium over CDP, no npm packages, own throwaway profile, no window).
//   node web/test/theme_page_test.mjs [--chromium /usr/bin/chromium] [--shots DIR]
// For each radio model: open the page, store a theme, pick a base colour, switch to light, set a manual colour; checks the
// codeplug object, the contrast warnings, the preview pixels (header and highlight = the generated RGB565 colours, as the
// panel shows them) and that no script error happened. Screenshots: screens/web_theme_<model>.png.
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
  for (let k = 0; k < 50; k++) { const r = await ev("!!(window.cps && document.querySelector('button[data-page=theme]'))"); if (r.result?.value) break; await sleep(200); }
  const r = await ev(`(async () => {
    const TH = await import("./js/theme.js"), C = await import("./js/codeplug.js");
    const out = {};
    document.querySelector("button[data-page=theme]").click();
    const on = document.querySelector("#thOn"); on.checked = true; on.dispatchEvent(new Event("change"));
    const b = document.querySelector("#thBase"); b.value = "#c02060"; b.dispatchEvent(new Event("change"));
    out.dark = JSON.parse(JSON.stringify(window.cps.st.cp.theme));
    const px = (which, x, y) => { const cv = document.querySelector('canvas[data-which="' + which + '"]'); const d = cv.getContext("2d").getImageData(2 * x, 2 * y, 1, 1).data; return TH.hexrgb([d[0], d[1], d[2]]); };
    const gen = TH.generate("#c02060", false).colors;
    out.headerPx = px("main", 60, 5); out.headerWant = TH.hexrgb(TH.x565(gen[TH.IDX.header]));
    out.hlPx = px("menu", 60, 12 + 2 * 11 + 1); out.hlWant = TH.hexrgb(TH.x565(gen[TH.IDX.hl]));
    out.canvases = document.querySelectorAll("#t-theme canvas").length;
    document.querySelectorAll('input[name=thMode]')[1].click();
    out.light = window.cps.st.cp.theme.light;
    const inputs = document.querySelectorAll('#thTable input[type=color]');
    inputs[1].value = "#e0e0e0"; inputs[1].dispatchEvent(new Event("change"));
    out.overrides = window.cps.st.cp.theme.overrides;
    out.warn = document.querySelector("#thWarn").textContent;
    out.rows = document.querySelectorAll("#thTable tbody tr").length;
    out.bytes = C.encode(window.cps.st.cp).length;
    out.round = JSON.stringify(C.decode(C.encode(window.cps.st.cp)).theme) === JSON.stringify(window.cps.st.cp.theme);
    return out;
  })()`);
  const o = r.result?.value || {};
  if (!r.result?.value) console.log(JSON.stringify(r).slice(0, 600));
  ok(o.dark && o.dark.base === "#C02060" && o.dark.light === false && o.dark.select === "custom", `${model}: theme stored, base #C02060`);
  ok(o.headerPx === o.headerWant, `${model}: preview header = generated colour`, `${o.headerPx} / ${o.headerWant}`);
  ok(o.hlPx === o.hlWant, `${model}: preview menu highlight = generated colour`, `${o.hlPx} / ${o.hlWant}`);
  ok(o.canvases === 3, `${model}: three previews (main, menu, TX popup)`);
  ok(o.light === true && o.rows === 25, `${model}: light mode, 25 roles in the table`);
  ok(o.overrides && o.overrides.text === "#E7E3E7", `${model}: manual colour kept as RGB565`, JSON.stringify(o.overrides));
  ok(/text on bg only/.test(o.warn || ""), `${model}: contrast warning for the manual text colour`);
  ok(o.round === true && o.bytes > 0, `${model}: codeplug round trip with section 17`);
  ok(errors.length === 0, `${model}: no script errors`, errors.join(" | "));
  const shot = await call("Page.captureScreenshot", { format: "png" }, sessionId);
  writeFileSync(join(shots, `web_theme_${model.toLowerCase()}.png`), Buffer.from(shot.result.data, "base64"));
  await call("Target.closeTarget", { targetId });
}
await call("Browser.close");
setTimeout(() => { chrome.kill(); server.close(); rmSync(prof, { recursive: true, force: true }); console.log(`RESULT: ${fail ? "FAIL" : "PASS"} (${pass}/${pass + fail})`); process.exit(fail ? 1 : 0); }, 800);
