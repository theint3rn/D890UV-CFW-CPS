// Theme preview: draws the cfw main screen and a menu with the radio's own layout (cfw/app/ui.c draw_main,
// draw_status_bar, ui_menu.c list), 5x7 font and RGB565 colours. D890UV 160x128, D168UV 128x160 (portrait).
// A preview, not the firmware: the emulator screenshots in cfw/screens/ are the reference.
import { FONT } from "./font5x7.js";
import { IDX, x565 } from "./theme.js";

const TXT = { D890UV: { modekey: "PF3/P1: change mode", vfo: "PF3:MODE P2:VFO" },
  D168UV: { modekey: "PF1: change mode", vfo: "PF2:VFO" } };

function fb(w, h) {
  const px = new Uint16Array(w * h);
  const rect = (x, y, rw, rh, c) => {
    for (let j = Math.max(0, y); j < Math.min(h, y + rh); j++) for (let i = Math.max(0, x); i < Math.min(w, x + rw); i++) px[j * w + i] = c;
  };
  const text = (x, y, s, fg, bg, sc = 1) => {
    for (const ch of s) {
      const code = ch.charCodeAt(0), g = FONT[code >= 0x20 && code <= 0x7e ? code - 0x20 : 0x3f - 0x20];
      for (let r = 0; r < 8; r++) {
        const bits = r < 7 ? g[r] : 0;
        for (let c = 0; c < 6; c++) rect(x + c * sc, y + r * sc, sc, sc, c < 5 && (bits & (0x10 >> c)) ? fg : bg);
      }
      x += 6 * sc;
    }
    return x;
  };
  const tw = (s, sc = 1) => s.length * 6 * sc;
  const frame = (x, y, rw, rh, c) => { rect(x, y, rw, 1, c); rect(x, y + rh - 1, rw, 1, c); rect(x, y, 1, rh, c); rect(x + rw - 1, y, 1, rh, c); };
  return { w, h, px, rect, text, tw, frame };
}

function statusBar(f, T) {
  f.rect(0, 0, f.w, 11, T.header);
  const mn = "FM", bw = f.tw(mn) + 4;
  f.rect(0, 0, bw, 11, T.mode_ok);
  f.text(2, 2, mn, T.badge_text, T.mode_ok);
  let x = bw + 3;
  x = f.text(x, 2, "SCAN", T.value, T.header) + 3;
  if (f.w >= 160) f.text(f.w - 19 - 26 - 33, 2, "12:34", T.header_text, T.header);
  const bx = f.w - 19, by = 2;
  f.frame(bx, by, 15, 8, T.icon);
  f.rect(bx + 15, by + 2, 2, 4, T.icon);
  for (let i = 0; i < 4; i++) f.rect(bx + 2 + i * 3, by + 2, 2, 4, i < 3 ? T.rx : T.icon_off);
  f.text(bx - 6 * 4 - 2, by, "7.9", T.header_text, T.header);
}
function softkeys(f, T, l, r) {
  f.rect(0, f.h - 12, f.w, 12, T.bar);
  f.text(3, f.h - 10, l, T.bar_text, T.bar);
  f.text(f.w - 3 - f.tw(r), f.h - 10, r, T.bar_text, T.bar);
}

function mainScreen(f, T, model, popup) {
  f.rect(0, 0, f.w, f.h, T.bg);
  statusBar(f, T);
  f.text(4, 15, "001 2M CALL", T.accent, T.bg);
  f.text(f.w - 10, 15, "C", T.dim, T.bg);
  const fq = "146.5200";
  f.text(Math.floor((f.w - f.tw(fq, 2)) / 2), 28, fq, T.text, T.bg, 2);
  f.rect(4, 50, 18, 10, T.mode_ok);
  f.text(7, 51, "RX", T.badge_text, T.mode_ok);
  const r = "-80dBm";
  f.text(f.w - f.tw(r) - 4, f.w < 160 ? f.h - 24 : 62, r, T.rx, T.bg);
  f.text(26, 51, "FM 25k T88.5", T.text, T.bg);
  f.text(26, 62, "SIMPLEX", T.dim, T.bg);
  f.rect(0, 75, f.w, 1, T.line);
  f.text(4, 81, "Analog FM", T.rx, T.bg);
  f.text(4, 90, TXT[model].modekey, T.dim, T.bg);
  f.text(4, 99, "Shift +0.600", T.warn, T.bg);
  softkeys(f, T, "MENU", TXT[model].vfo);
  if (popup) {
    f.rect(8, 38, f.w - 16, 44, T.popup);
    f.frame(8, 38, f.w - 16, 44, T.tx); f.frame(9, 39, f.w - 18, 42, T.tx);
    const t = "TX", sc = 2;
    f.text(Math.floor((f.w - f.tw(t, sc)) / 2), 44, t, T.text, T.popup, sc);
    const s = "TX TIMEOUT";
    f.text(Math.floor((f.w - f.tw(s)) / 2), 66, s, T.tx, T.popup);
  }
}

function menuScreen(f, T) {
  const ROW_H = 11, TOP_Y = 12, ROWS = Math.floor((f.h - TOP_Y - 13 - 9) / ROW_H);
  f.rect(0, 0, f.w, f.h, T.bg);
  f.rect(0, 0, f.w, 11, T.header);
  f.text(2, 2, "SETTINGS 3/24", T.title, T.header);
  const items = [["Squelch", "3"], ["TOT", "60s"], ["Theme", "Custom"], ["VOX", "Off"], ["Key beep", "On"], ["Volume", "8"],
    ["Backlight", "3"], ["Light time", "10s"], ["Power save", "Off"], ["Auto off", "Off"]];
  for (let k = 0; k < ROWS && k < items.length; k++) {
    const s = k === 2, bg = s ? T.hl : T.bg, fg = s ? T.hl_text : T.text, y = TOP_Y + k * ROW_H;
    f.rect(0, y, f.w, ROW_H, bg);
    f.text(3, y + 2, items[k][0], fg, bg);
    const v = items[k][1];
    f.text(f.w - 3 - f.tw(v), y + 2, v, s ? T.hl_text : T.accent, bg);
  }
  const hgt = ROWS * ROW_H, bh = Math.floor(hgt * ROWS / 24), by = TOP_Y + Math.floor(hgt * 2 / 24);
  f.rect(f.w - 1, TOP_Y, 1, hgt, T.line);
  f.rect(f.w - 1, by, 1, bh < 3 ? 3 : bh, T.value);
  f.text(3, f.h - 22, "colours; Custom = CPS", T.dim, T.bg);
  softkeys(f, T, "SELECT", "BACK");
}

/** draw `which` ("main", "menu", "tx") into canvas at `scale`; colors = RGB565 per role */
export function drawPreview(canvas, colors, model = "D890UV", which = "main", scale = 2) {
  const T = Object.fromEntries(Object.entries(IDX).map(([n, i]) => [n, colors[i]]));
  const w = model === "D168UV" ? 128 : 160, h = model === "D168UV" ? 160 : 128;
  const f = fb(w, h);
  if (which === "menu") menuScreen(f, T); else mainScreen(f, T, model, which === "tx");
  canvas.width = w * scale; canvas.height = h * scale;
  const ctx = canvas.getContext("2d"), img = ctx.createImageData(w * scale, h * scale);
  for (let y = 0; y < h * scale; y++) for (let x = 0; x < w * scale; x++) {
    const [r, g, b] = x565(f.px[Math.floor(y / scale) * w + Math.floor(x / scale)]), o = 4 * (y * w * scale + x);
    img.data[o] = r; img.data[o + 1] = g; img.data[o + 2] = b; img.data[o + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  return f;
}
