// cfw colour themes: palette generator, presets, codeplug theme record (section 17). Port of cps/theme.py;
// tests/vectors/themes.json keeps both byte-identical (web/test/run_tests.mjs). Only + - * / on doubles,
// Math.pow for the WCAG luminance, rounding with floor(x + 0.5).
import { crc32 } from "./codeplug.js";

export const ROLES = [
  ["bg", [0, 0, 0], "screen background"],
  ["text", [255, 255, 255], "normal text"],
  ["dim", [110, 110, 110], "dim text, hints"],
  ["accent", [0, 200, 220], "accent: VFO label, info popups, board name, menu values"],
  ["value", [250, 210, 0], "highlighted values: frequency, voice call, cursor, scroll bar"],
  ["header", [30, 80, 200], "header / status bar"],
  ["title", [250, 210, 0], "header title"],
  ["header_text", [255, 255, 255], "clock, battery volts and SMS icon on the header"],
  ["bar", [40, 40, 48], "soft-key bar"],
  ["bar_text", [255, 255, 255], "soft-key text"],
  ["hl", [0, 200, 220], "menu / list highlight"],
  ["hl_text", [0, 0, 0], "text on the highlight"],
  ["rx", [40, 200, 60], "RX / carrier / OK (green, hue-locked)"],
  ["tx", [230, 30, 30], "TX / error (red, hue-locked)"],
  ["warn", [255, 140, 0], "warning (orange, hue-locked)"],
  ["mode_ok", [40, 200, 60], "mode badge: mode works"],
  ["mode_part", [255, 140, 0], "mode badge: decode only"],
  ["mode_no", [230, 30, 30], "mode badge: not available"],
  ["badge_off", [110, 110, 110], "RX badge without a carrier"],
  ["badge_text", [0, 0, 0], "text on the RX and mode badges"],
  ["tx_text", [255, 255, 255], "text on the TX badge"],
  ["icon", [255, 255, 255], "battery icon frame"],
  ["icon_off", [40, 40, 48], "empty battery segments"],
  ["popup", [0, 0, 0], "popup background (the frame takes the popup's own colour)"],
  ["line", [40, 40, 48], "separator lines, scroll bar track"],
];
export const NAMES = ROLES.map((r) => r[0]);
export const N = ROLES.length;
export const IDX = Object.fromEntries(NAMES.map((n, i) => [n, i]));
export const SEMANTIC = ["rx", "tx", "warn", "mode_ok", "mode_part", "mode_no"];
export const PRESETS = ["custom", "default", "dark", "light", "contrast"];
export const PRESET_BASE = { dark: [0x3478f6, false], light: [0x1e5ac8, true] };
export const MIN_CONTRAST = 4.5;
export const PAIRS = [["text", "bg"], ["dim", "bg"], ["accent", "bg"], ["value", "bg"], ["rx", "bg"], ["tx", "bg"], ["warn", "bg"],
  ["title", "header"], ["header_text", "header"], ["bar_text", "bar"], ["hl_text", "hl"],
  ["badge_text", "badge_off"], ["badge_text", "mode_ok"], ["badge_text", "mode_part"], ["badge_text", "mode_no"],
  ["tx_text", "tx"], ["text", "popup"], ["accent", "popup"]];
export const WARN_PAIRS = [["warn", "header"], ["value", "header"], ["rx", "header"], ["dim", "header"], ["tx", "header"]];
export const REC_SIZE = 64;
export const VERSION = 1;
const TEXTS = ["hl_text", "badge_text", "tx_text"];

const rnd = (x) => Math.floor(x + 0.5);
export const q565 = ([r, g, b]) => ((r & 0xf8) << 8) | ((g & 0xfc) << 3) | (b >> 3);
export function x565(c) {
  const r5 = (c >> 11) & 31, g6 = (c >> 5) & 63, b5 = c & 31;
  return [(r5 << 3) | (r5 >> 2), (g6 << 2) | (g6 >> 4), (b5 << 3) | (b5 >> 2)];
}
export const hexrgb = (rgb) => "#" + rgb.map((v) => v.toString(16).toUpperCase().padStart(2, "0")).join("");
export function parseHex(s) {
  const t = String(s).trim().replace(/^#/, "");
  if (!/^[0-9a-fA-F]{6}$/.test(t)) throw new Error(`colour must be #RRGGBB: '${s}'`);
  const v = parseInt(t, 16);
  return [v >> 16, (v >> 8) & 255, v & 255];
}
function lin(v8) {
  const c = v8 / 255.0;
  return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}
export function luminance565(c) {
  const [r, g, b] = x565(c);
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}
export function contrast(a, b) {
  let la = luminance565(a), lb = luminance565(b);
  if (la < lb) [la, lb] = [lb, la];
  return (la + 0.05) / (lb + 0.05);
}
export function rgbToHsl(rgb) {
  const r = rgb[0] / 255.0, g = rgb[1] / 255.0, b = rgb[2] / 255.0;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
  const l = (mx + mn) / 2.0;
  if (mx === mn) return [0.0, 0.0, l];
  const d = mx - mn;
  const s = l > 0.5 ? d / (2.0 - mx - mn) : d / (mx + mn);
  let h;
  if (mx === r) h = (g - b) / d + (g < b ? 6.0 : 0.0);
  else if (mx === g) h = (b - r) / d + 2.0;
  else h = (r - g) / d + 4.0;
  return [h / 6.0, s, l];
}
function hue(p, q, t) {
  if (t < 0) t += 1.0;
  if (t > 1) t -= 1.0;
  if (t < 1 / 6.0) return p + (q - p) * 6.0 * t;
  if (t < 0.5) return q;
  if (t < 2 / 3.0) return p + (q - p) * (2 / 3.0 - t) * 6.0;
  return p;
}
export function hslToRgb(h, s, l) {
  h = h - Math.floor(h);
  s = Math.min(1.0, Math.max(0.0, s));
  l = Math.min(1.0, Math.max(0.0, l));
  if (s === 0) { const v = rnd(l * 255); return [v, v, v]; }
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  return [1 / 3.0, 0.0, -1 / 3.0].map((k) => rnd(hue(p, q, h + k) * 255));
}
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const fmt2 = (x) => x.toFixed(2);

export const defaultColors = () => ROLES.map((r) => q565(r[1]));
export function highContrast() {
  const t = { bg: [0, 0, 0], text: [255, 255, 255], dim: [200, 200, 200], accent: [0, 255, 255], value: [255, 255, 0],
    header: [0, 0, 0], title: [255, 255, 0], header_text: [255, 255, 255], bar: [0, 0, 0], badge_off: [160, 160, 160],
    bar_text: [255, 255, 255], hl: [255, 255, 0], hl_text: [0, 0, 0], rx: [0, 255, 0], tx: [255, 64, 64], warn: [255, 160, 0],
    mode_ok: [0, 255, 0], mode_part: [255, 160, 0], mode_no: [255, 64, 64], badge_text: [0, 0, 0], tx_text: [0, 0, 0],
    icon: [255, 255, 255], icon_off: [90, 90, 90], popup: [0, 0, 0], line: [160, 160, 160] };
  return NAMES.map((n) => q565(t[n]));
}
function plan0(h, s, l, light) {
  const G = 125 / 360.0, R = 0.0, O = 30 / 360.0;
  const sb = Math.min(s, 0.5), sa = Math.max(s, 0.55), h2 = h + 30 / 360.0;
  let p;
  if (!light) {
    p = { bg: [h, sb * 0.6, 0.07], text: [h, 0.15, 0.94], dim: [h, 0.10, 0.65],
      accent: [h, sa, clamp(l, 0.55, 0.72)], value: [h2, Math.max(s, 0.6), 0.70],
      header: [h, Math.max(s, 0.45), 0.22], title: [h2, 0.9, 0.82], header_text: [h, 0.10, 0.96],
      bar: [h, sb * 0.5, 0.17], bar_text: [h, 0.15, 0.94], hl: [h, sa, clamp(l, 0.45, 0.62)],
      rx: [G, 0.70, 0.50], tx: [R, 0.80, 0.58], warn: [O, 0.95, 0.55],
      icon: [h, 0.15, 0.94], icon_off: [h, 0.15, 0.28], popup: [h, sb * 0.6, 0.12], line: [h, sb * 0.5, 0.22] };
  } else {
    p = { bg: [h, sb * 0.5, 0.96], text: [h, 0.25, 0.10], dim: [h, 0.12, 0.38],
      accent: [h, sa, clamp(l, 0.28, 0.40)], value: [h2, Math.max(s, 0.6), 0.30],
      header: [h, Math.max(s, 0.5), 0.84], title: [h, Math.max(s, 0.6), 0.25], header_text: [h, 0.25, 0.10],
      bar: [h, sb * 0.5, 0.86], bar_text: [h, 0.25, 0.10], hl: [h, sa, clamp(l, 0.40, 0.55)],
      rx: [G, 0.75, 0.28], tx: [R, 0.80, 0.42], warn: [O, 0.95, 0.33],
      icon: [h, 0.25, 0.10], icon_off: [h, 0.15, 0.78], popup: [h, sb * 0.5, 0.92], line: [h, sb * 0.5, 0.80] };
  }
  p.mode_ok = [G, 0.70, 0.50]; p.mode_part = [O, 0.95, 0.55]; p.mode_no = [R, 0.80, 0.58];
  p.badge_off = !light ? [h, 0.08, 0.56] : [h, 0.10, 0.72];
  return p;
}
const c565 = (hsl) => q565(hslToRgb(hsl[0], hsl[1], hsl[2]));
function bw(h, bgs) {
  const dark = [h, 0.30, 0.06], white = [h, 0.10, 0.97];
  const cd = Math.min(...bgs.map((b) => contrast(c565(dark), b)));
  const cw = Math.min(...bgs.map((b) => contrast(c565(white), b)));
  return cd >= cw ? dark : white;
}
function fix(hsl, bg) {
  const [h, s, l] = hsl;
  const darkerFirst = luminance565(bg) > 0.18;
  for (const down of darkerFirst ? [true, false] : [false, true]) {
    let ll = l;
    for (let k = 0; k < 60; k++) {
      ll = down ? ll - 0.02 : ll + 0.02;
      if (ll < 0 || ll > 1) break;
      if (contrast(q565(hslToRgb(h, s, ll)), bg) >= MIN_CONTRAST) return [[h, s, ll], true];
    }
  }
  return [hsl, false];
}

/** base '#RRGGBB' or [r,g,b] -> { colors: N RGB565, warnings: [str] }; overrides {role: '#RRGGBB'} are only checked */
export function generate(base, light = false, overrides = null) {
  const rgb = typeof base === "string" ? parseHex(base) : base;
  const [h, s, l] = rgbToHsl(rgb);
  const plan = plan0(h, s, l, light);
  const warns = [], col = {};
  const setc = (n) => { col[n] = c565(plan[n]); };
  for (const n of Object.keys(plan)) setc(n);
  for (const [fg, bg] of PAIRS) {
    if (TEXTS.includes(fg)) continue;
    const c = contrast(col[fg], col[bg]);
    if (c < MIN_CONTRAST) {
      const [nw, ok] = fix(plan[fg], col[bg]);
      plan[fg] = nw; setc(fg);
      warns.push(`${fg} on ${bg} ${fmt2(c)}:1 -> ${ok ? "fixed" : "still"} ${fmt2(contrast(col[fg], col[bg]))}:1`);
    }
  }
  plan.hl_text = bw(h, [col.hl]);
  plan.badge_text = bw(h, [col.badge_off, col.mode_ok, col.mode_part, col.mode_no]);
  plan.tx_text = bw(h, [col.tx]);
  for (const n of TEXTS) setc(n);
  for (const [fg, bg] of PAIRS) {
    if (!TEXTS.includes(fg)) continue;
    const c = contrast(col[fg], col[bg]);
    if (c < MIN_CONTRAST) {
      const [nw, ok] = fix(plan[bg], col[fg]);
      plan[bg] = nw; setc(bg);
      warns.push(`${bg} under ${fg} ${fmt2(c)}:1 -> ${ok ? "fixed" : "still"} ${fmt2(contrast(col[fg], col[bg]))}:1`);
    }
  }
  const out = NAMES.map((n) => col[n]);
  const ov = overrides || {};
  for (const k of Object.keys(ov).sort()) {
    if (!(k in IDX)) throw new Error(`unknown theme role '${k}'`);
    out[IDX[k]] = q565(parseHex(ov[k]));
  }
  return { colors: out, warnings: warns.concat(check(out, Object.keys(ov).length === 0)) };
}

export function check(colors, generated = false) {
  const w = [];
  for (const [fg, bg] of PAIRS) {
    const c = contrast(colors[IDX[fg]], colors[IDX[bg]]);
    if (c < MIN_CONTRAST && !generated) w.push(`${fg} on ${bg} only ${fmt2(c)}:1 (needs ${MIN_CONTRAST.toFixed(1)}:1)`);
    else if (c < MIN_CONTRAST) w.push(`${fg} on ${bg} only ${fmt2(c)}:1 after the fix`);
  }
  for (const [fg, bg] of WARN_PAIRS) {
    const c = contrast(colors[IDX[fg]], colors[IDX[bg]]);
    if (c < 3.0) w.push(`${fg} text on ${bg} ${fmt2(c)}:1 (status bar, below 3:1)`);
  }
  return w;
}

export function presetColors(name) {
  if (name === "default") return defaultColors();
  if (name === "contrast") return highContrast();
  const [base, light] = PRESET_BASE[name];
  return generate("#" + base.toString(16).toUpperCase().padStart(6, "0"), light).colors;
}

/** section 17 record (64 B), see cps/theme.py */
export function encodeRecord(colors, baseRgb, light, manual, select) {
  const b = new Uint8Array(REC_SIZE), dv = new DataView(b.buffer);
  dv.setUint16(0, VERSION, true); b[2] = N; b[3] = (light ? 1 : 0) | (manual ? 2 : 0);
  dv.setUint32(4, baseRgb >>> 0, true);
  colors.forEach((c, i) => dv.setUint16(8 + 2 * i, c, true));
  b[58] = select;
  dv.setUint32(60, crc32(b, 0, 60), true);
  return b;
}
export function decodeRecord(b) {
  if (!b || b.length !== REC_SIZE) return null;
  const dv = new DataView(b.buffer, b.byteOffset, b.length);
  if (dv.getUint32(60, true) !== crc32(b, 0, 60)) return null;
  if (dv.getUint16(0, true) !== VERSION || b[2] !== N) return null;
  const colors = [];
  for (let i = 0; i < N; i++) colors.push(dv.getUint16(8 + 2 * i, true));
  return { colors, base_rgb: dv.getUint32(4, true), light: !!(b[3] & 1), manual: !!(b[3] & 2), select: b[58] };
}
export const previewRows = (colors) => NAMES.map((n, i) => [n, hexrgb(x565(colors[i])), colors[i].toString(16).toUpperCase().padStart(4, "0")]);
