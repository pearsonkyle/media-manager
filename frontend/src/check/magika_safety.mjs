// Is this file really the video, image, audio or subtitle it claims to be? Browser and Node 20+.
//
//   import * as ort from "onnxruntime-web";
//   import { load } from "./magika_safety.mjs";
//   const { check } = await load(ort);
//   const r = await check(file);            // File or Blob. In Node: check("path/to/film.mkv")
//   r.ok, r.label, r.score, r.hidden, r.reason, r.risk, r.signs
//
// Same checks as magika_safety.py: format rules for the file's extension, a search of the whole file for programs, archives
// and unexplained data, and the patched Magika model. Files are read in pieces and never leave the device.
//
// With a bundler, or to host the files elsewhere: load(ort, { modelUrl, configUrl }).

import { suspectBlob } from "./suspect.mjs";

export const MEDIA = new Set(["avi", "mp4", "mkv", "webm", "qt", "flv", "3gp", "mpegts", "mp3", "wav", "flac", "ogg", "png",
  "jpeg", "gif", "webp", "bmp", "tiff", "srt", "vtt"]);
const WEB_CODE = /<\s*(script|iframe|object|embed|img|svg|link|meta|style)\b|<[^>]*\bon\w+\s*=|(java|vb)script:/i;  // kept; webCode() is linear
const WEB_TAG = /<\s*(script|iframe|object|embed|img|svg|link|meta|style)\b|(java|vb)script:/i;
const WEB_ON = /\bon\w+\s*=/gi;
// Linear-time equivalent of WEB_CODE.test: a long run of "<" without ">" used to backtrack quadratically.
function webCode(text) {
  if (!text) return false;
  if (WEB_TAG.test(text)) return true;
  let m;
  WEB_ON.lastIndex = 0;
  while ((m = WEB_ON.exec(text))) {
    const iLt = text.lastIndexOf("<", m.index), iGt = text.lastIndexOf(">", m.index);
    if (iLt >= 0 && iLt > iGt) return true;
  }
  return false;
}
// labels for things that run. A confident one overrules the format rules
const RUNS = new Set(["pebin", "elf", "macho", "dex", "jar", "apk", "javabytecode", "lnk", "msi", "batch", "powershell", "shell", "vba", "javascript",
  "typescript", "python", "pythonbytecode", "php", "perl", "ruby", "lua", "html", "autoit", "autohotkey", "winregistry", "internetshortcut", "coff", "swf", "wasm"]);
const IN_NODE = typeof process !== "undefined" && !!process.versions?.node;

const bytesOf = async (blob, at, n) => new Uint8Array(await blob.slice(at, at + n).arrayBuffer());

async function local(name) {
  const url = new URL(name, globalThis.document?.baseURI && name[0] !== "." ? document.baseURI : import.meta.url);
  if (IN_NODE && url.protocol === "file:") return new Uint8Array(await (await import("node:fs/promises")).readFile(url));
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
}

// ------------------------------------------------------------------ whole-file scan (embedded.py)
const latin = (s) => Uint8Array.from(s, (c) => c.charCodeAt(0));
const group = (list, key) => list.reduce((a, m) => a.set(key(m), [...(a.get(key(m)) || []), m]), new Map());
const MAGICS = ["MZ", "\x7fELF", "PK\x03\x04", "Rar!\x1a\x07", "7z\xbc\xaf\x27\x1c", "MSCF\0\0\0\0",
  "L\0\0\0\x01\x14\x02\0\0\0\0\0\xc0\0\0\0\0\0\0\x46", "\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "\xfe\xed\xfa\xce",
  "\xfe\xed\xfa\xcf", "\xce\xfa\xed\xfe", "\xcf\xfa\xed\xfe", "\xca\xfe\xba\xbe", "dex\n0", "\xfd7zXZ\0", "\x01CD001\x01\0"].map(latin);
// long enough that finding one is never chance
const PLAIN = Object.entries({ TVqQAAMAAAAEAAAA: "Windows program (base64)", TVpQAAIAAAAEAA8A: "Windows program (base64)",
  "\n@echo off\r\n": "Windows batch script", "#!/bin/sh\n": "shell script", "#!/bin/bash\n": "shell script",
  "#!/usr/bin/env ": "script", "powershell.exe -": "PowerShell command", "WScript.CreateObject(": "Windows script",
  "<HTA:APPLICATION": "HTML application", "%PDF-1.": "PDF", "1AY&SY": "bzip2 archive" }).map(([t, what]) => ({ m: latin(t), what }));
const NEEDLES = group([...MAGICS.map((m) => ({ m })), ...PLAIN], (n) => n.m[0] | (n.m[1] << 8));
const WANTED = new Uint8Array(65536);                              // is this pair of bytes the start of anything?
for (const k of NEEDLES.keys()) WANTED[k] = 1;
const ATTACHMENT = 0x61 | (0xa7 << 8);
WANTED[ATTACHMENT] = 2;
// every Windows program carries one of these. XOR of neighbouring bytes is the same whatever single-byte key hid it
const STUBS = ["This program cannot be run in DOS mode", "This program must be run under Win32"].map(latin);
const STUB_DIFFS = STUBS.map((s) => s.slice(1).map((c, i) => c ^ s[i]));
const PROGRAM = /^[\x20-\x7e\x80-\xff]+\.(exe|scr|com|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|lnk|msi|dll|jar|sh|py|url|iso|zip|rar|7z)[ \t\n\r\f\v]*$/i;
const MP4 = new Set("ftyp moov mdat free skip wide pnot moof mfra sidx ssix styp uuid udta meta emsg prft pdin junk imda".split(" "));
const ZIP_METHODS = new Set([0, 8, 9, 12, 14, 93, 95, 98, 99]);
const CHUNK = 8 * 2 ** 20, OVERLAP = 1024, SPARE = 4096;           // genuine files can have a little padding after the end

const starts = (b, m, i = 0) => { for (let k = 0; k < m.length; k++) if (b[i + k] !== m[k]) return false; return true; };
const str = (b, a = 0, z = b.length) => String.fromCharCode(...b.subarray(a, z));
const view = (b) => new DataView(b.buffer, b.byteOffset, b.length);

function crc32(b) {
  let c = ~0;
  for (const x of b) { c ^= x; for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0); }
  return ~c >>> 0;
}

async function whatIs(magic, at, size, read) {
  const b = await read(at, 64), v = view(b);
  switch (magic[0]) {
    case 0x4d: {
      if (magic[1] === 0x53) return b.length >= 26 && b[24] === 3 && b[25] === 1 ? "CAB archive" : null;
      if (b.length < 64) return null;
      const pe = at + v.getUint32(60, true);
      if (pe < at + 64 || pe > Math.min(size - 24, at + 2 ** 20)) return null;
      const h = await read(pe, 24);
      if (h[0] !== 0x50 || h[1] !== 0x45 || h[2] || h[3]) return null;
      const sections = h[6] | (h[7] << 8), opt = h[20] | (h[21] << 8);
      return sections >= 1 && sections <= 96 && opt >= 96 && opt <= 1024 ? "Windows program" : null;
    }
    case 0x7f: {
      if (b.length < 24 || ![1, 2].includes(b[4]) || ![1, 2].includes(b[5]) || b[6] !== 1 || b.subarray(9, 16).some(Boolean)) return null;
      const kind = v.getUint16(16, b[5] === 1);
      return kind >= 1 && kind <= 4 ? "Linux program" : null;
    }
    case 0x50: {
      if (b.length < 31) return null;
      const n = v.getUint16(26, true), extra = v.getUint16(28, true);
      if ((v.getUint16(4, true) & 0xff) > 63 || !ZIP_METHODS.has(v.getUint16(8, true)) || n < 1 || n > 512 || extra >= 4096) return null;
      const name = await read(at + 30, n);
      return name.length === n && !name.some((c) => c < 32 || c === 127) ? "ZIP archive" : null;
    }
    case 0x52: return b[6] === 0 || (b[6] === 1 && b[7] === 0) ? "RAR archive" : null;
    case 0x37: return b.length >= 32 && b[6] === 0 ? "7z archive" : null;
    case 0x4c: return "Windows shortcut";
    case 0xd0: return b.length >= 32 && b[28] === 0xfe && b[29] === 0xff && (b[26] === 3 || b[26] === 4) && b[27] === 0 ? "Office or MSI file" : null;
    case 0xca: {
      if (b.length < 8) return null;
      const a = v.getUint32(4), c = b.length >= 12 ? v.getUint32(8) : 0;
      if (a >= 45 && a <= 80) return "Java program";
      return a >= 1 && a <= 10 && [7, 12, 18].includes(c & 0xffffff) ? "macOS program" : null;
    }
    case 0x64: return b.length >= 8 && b.subarray(4, 7).every((c) => c >= 48 && c <= 57) && b[7] === 0 ? "Android program" : null;
    case 0xfd: return b.length >= 12 && crc32(b.subarray(6, 8)) === v.getUint32(8, true) ? "XZ archive" : null;
    case 0x01: return "disc image";
    default: {                                                          // Mach-O
      if (b.length < 28) return null;
      const le = b[0] !== 0xfe, u = (i) => v.getUint32(i, le);
      return [7, 12, 18].includes(u(4) & 0xffffff) && u(12) >= 1 && u(12) <= 12 && u(16) >= 1 && u(16) <= 1000 && u(20) <= 2 ** 20 ? "macOS program" : null;
    }
  }
}

/** Name of a program or archive attached to a Matroska file, if b holds such an attachment's name. */
export function attachedProgram(b) {
  for (let i = b.indexOf(0x46); i >= 0; i = b.indexOf(0x46, i + 1)) {
    if (b[i + 1] !== 0x6e || !(b[i + 2] > 0x3f) || b[i + 2] === 0x80) continue;
    const long = b[i + 2] < 0x80;
    if (long && i + 3 >= b.length) continue;
    const n = long ? ((b[i + 2] & 0x3f) << 8) | b[i + 3] : b[i + 2] & 0x7f, at = i + (long ? 4 : 3);
    const name = n <= 1024 ? str(b, at, at + n).replace(/\0+$/, "") : "";
    if (PROGRAM.test(name)) return new TextDecoder().decode(latin(name));
  }
  return null;
}

/** Matroska's variable-length number at i: [value, next i]. Unknown length is -1, not enough bytes is null. */
function vint(b, i) {
  const n = i < b.length && b[i] ? Math.clz32(b[i]) - 23 : 9;
  if (n > 8 || i + n > b.length) return [null, i];
  let v = b[i] & (0xff >> n), ones = v === 0xff >> n;
  for (let k = 1; k < n; k++) { v = v * 256 + b[i + k]; ones &&= b[i + k] === 255; }
  return [ones ? -1 : v, i + n];
}

/** Offset where the video's own structure ends, or null when the format doesn't say. */
async function endOfMedia(blob) {
  const size = blob.size, head = await bytesOf(blob, 0, 12), get = (at, n) => bytesOf(blob, at, n);
  let at = 0;
  if (MP4.has(str(head, 4, 8))) {
    while (at + 8 <= size) {
      const b = await get(at, 16), v = view(b);
      let n = v.getUint32(0);
      if (n === 1) n = b.length >= 16 ? Number(v.getBigUint64(8)) : 0; else if (!n) n = size - at;
      if (n < 8 || !MP4.has(str(b, 4, 8))) return at;
      at += n;
    }
    return at;
  }
  if (str(head, 0, 4) === "RIFF" && str(head, 8) === "AVI ") {
    while (at + 12 <= size) {
      const b = await get(at, 8);
      if (str(b, 0, 4) !== "RIFF") break;
      const n = view(b).getUint32(4, true);
      if (n < 4) return null;                                           // never finalised
      at += 8 + n + (n & 1);
    }
    return at;
  }
  const EBML = "\x1aE\xdf\xa3";
  if (str(head, 0, 4) === EBML) {
    for (;;) {
      for (const id of [EBML, "\x18\x53\x80\x67"]) {
        const b = await get(at, 12);
        if (str(b, 0, Math.min(4, b.length)) !== id) return at;
        const [n, i] = vint(b.subarray(4), 0);
        if (n === null || n < 0) return null;
        at += 4 + i + n;
      }
    }
  }
  return null;
}

async function tail(blob) {
  const end = await endOfMedia(blob);
  if (end === null || blob.size - end <= SPARE) return null;
  for (let i = end; i < blob.size; i += CHUNK) {
    if ((await bytesOf(blob, i, CHUNK)).some(Boolean)) return { offset: end, what: "block of unexplained data" };   // zeros: an unfinished download
  }
  return null;
}

/** [{offset, what}] for the first few programs, archives or unexplained data anywhere in the file. onProgress(0..1) is optional. */
export async function findHidden(blob, { limit = 5, onProgress } = {}) {
  const out = [], size = blob.size;
  if (!size) return out;
  const mkv = str(await bytesOf(blob, 0, 4)) === "\x1aE\xdf\xa3", extra = await tail(blob);
  const [d0, d1] = STUB_DIFFS, first = d0[0] | (d0[1] << 8);           // both stubs start "This program ", so one test does
  for (let start = 0; start < size; start += CHUNK) {
    const part = await bytesOf(blob, start, CHUNK + OVERLAP);
    const read = async (at, n) => (at >= start && at + n <= start + part.length
      ? part.subarray(at - start, at - start + n) : bytesOf(blob, at, n));
    const end = Math.min(CHUNK, part.length), hits = [], seen = new Set();
    let a = part[0], b = part[1], dPrev = a ^ b;
    for (let i = 0; i < end; i++) {
      const c = part[i + 2], d = b ^ c;
      if (WANTED[a | (b << 8)]) hits.push(i);
      if ((dPrev | (d << 8)) === first && a !== 0x54) {
        for (const x of [d0, d1]) {
          let k = 2;
          while (k < x.length && (part[i + k] ^ part[i + k + 1]) === x[k]) k++;
          if (k === x.length && i + k < part.length && !seen.has(x)) { seen.add(x); out.push({ offset: start + i, what: "scrambled Windows program" }); }
        }
      }
      a = b; b = c; dPrev = d;
    }
    for (const i of hits) {
      const pair = part[i] | (part[i + 1] << 8);
      if (pair === ATTACHMENT) {
        if (!mkv) continue;
        const [n, k] = vint(part.subarray(i + 2, i + 10), 0);
        if (n && part[i + 2 + k] === 0x46 && attachedProgram(part.subarray(i, i + 1024))) out.push({ offset: start + i, what: "program or archive attached to the video" });
        continue;
      }
      for (const { m, what } of NEEDLES.get(pair)) {
        if (!starts(part, m, i)) continue;
        if (!what) { const w = await whatIs(m, start + i, size, read); if (w) out.push({ offset: start + i, what: w }); continue; }
        if (seen.has(m) || (what === "bzip2 archive" && !/^BZh[1-9]$/.test(str(await read(Math.max(0, start + i - 4), Math.min(4, start + i)))))) continue;
        seen.add(m);
        out.push({ offset: start + i, what });
      }
    }
    onProgress?.(Math.min(1, (start + CHUNK) / size));
    if (out.length >= limit) break;
  }
  if (extra && !out.some((h) => h.offset >= extra.offset)) out.push(extra);
  return out.sort((x, y) => x.offset - y.offset || (x.what < y.what ? -1 : 1)).slice(0, limit);
}

// ------------------------------------------------------------------ format rules (formats.py)
export const VIDEO_EXT = new Set(".mkv .mp4 .avi .m4v .mpg .mpeg .mov .wmv .ts .m2ts .webm .flv .divx .ogm .vob".split(" "));
export const SUBTITLE_EXT = new Set(".srt .ass .ssa .sub .idx .vtt .sup .smi".split(" "));
const BOXES = new Set(["ftyp", "moov", "mdat", "free", "skip", "wide", "pnot"]);
const STYLED = /^\s*\[(Script Info|V4\+? Styles|Events)\]/im;
const SUBTITLE = {
  ".srt": /^\s*(\d+\s*\n\s*)?\d+:\d\d:\d\d\s*[,.:]\s*-?\d+\s*-->/, ".vtt": /^\s*WEBVTT/i, ".ass": STYLED, ".ssa": STYLED,
  ".smi": /^\s*<SAMI/i, ".idx": /^\s*# VobSub index file/i,
  ".sub": /^\s*\{\d+\}\{\d*\}|\d+:\d\d:\d\d[.,:]\d+\s*(,|-->)\s*\d+:\d\d:\d\d|^\s*\[\d+\]\[\d*\]/im,
};
const KNOWN_BAD = [["MZ", "a Windows program"], ["\x7fELF", "a Linux program"], ["#!", "a script"], ["L\0\0\0\x01\x14\x02\0", "a Windows shortcut"],
  ["PK\x03\x04", "a ZIP archive"], ["Rar!", "a RAR archive"], ["7z\xbc\xaf", "a 7z archive"], ["%PDF", "a PDF"]];
const ASF = "\x30\x26\xb2\x75\x8e\x66\xcf\x11";
const hex = (h) => String.fromCharCode(...h.match(/../g).map((x) => parseInt(x, 16)));
const ASF_BAD = [["301afb1e620bd011a39b00a0c90348f6", "has commands that can open web pages"], ["fbb3112223bdd211b4b700a0c955fc6e", "is locked with DRM"],
  ["14e68a292226174cb935dae07ee9289c", "is locked with DRM"], ["338505438169e6499b74ad12cb86d58c", "is locked with DRM"]].map(([h, w]) => [hex(h), w]);
const bin = (b) => { let s = ""; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768)); return s; };

function isVideo(b) {
  const s = str(b, 0, 12);
  if (s.startsWith("\x1aE\xdf\xa3") || BOXES.has(s.slice(4, 8)) || (s.startsWith("RIFF") && s.slice(8) === "AVI ")) return true;
  if (s.startsWith("\0\0\x01\xba") || s.startsWith("\0\0\x01\xb3") || s.startsWith(ASF) || s.startsWith("FLV\x01")) return true;
  if (s.startsWith("OggS") && str(b, 0, 512).includes("video")) return true;
  return [[0, 188], [4, 192]].some(([at, n]) => b.length > at + 5 * n && [0, 1, 2, 3, 4].every((i) => b[at + i * n] === 0x47));
}

async function mp4StartsOk(blob, b) {
  const v = view(b);
  let n = v.getUint32(0);
  if (n === 1) n = b.length >= 16 ? Number(v.getBigUint64(8)) : 0; else if (!n) n = blob.size;
  if (n < 8 || n > blob.size) return false;
  const next = await bytesOf(blob, n, 8);
  return !next.length || (next.length === 8 && next.subarray(4).every((c) => (c >= 48 && c <= 57) || (c >= 65 && c <= 90) || (c >= 97 && c <= 122)));
}

function subtitleText(b) {
  if ((b[0] === 0xff && b[1] === 0xfe) || (b[0] === 0xfe && b[1] === 0xff)) return new TextDecoder(b[0] === 0xff ? "utf-16le" : "utf-16be").decode(b);
  let zeros = 0;
  for (const c of b) zeros += !c;
  return zeros > Math.floor(b.length / 20) ? null : new TextDecoder().decode(zeros ? b.filter(Boolean) : b);
}

/** More text under one cue than any real subtitle has: a script pasted below a genuine first line. */
function otherText(t, lines, chars) {
  let n = 0, k = 0;
  for (const line of t.split(/[\r\n]+/)) {
    if (/\d+:\d\d[.,:]\d+\s*-->/.test(line)) n = k = 0;
    else if (line.trim() && (++n > lines || (k += [...line].length) > chars)) return true;
  }
  return false;
}

/** null if the contents fit the kind of file its extension says, else what's wrong. Same rules as the media app's downloads. */
export async function problem(blob, ext, { hidden, onProgress } = {}) {
  ext = ext.toLowerCase();
  const subtitle = SUBTITLE_EXT.has(ext), b = await bytesOf(blob, 0, 65536), s = str(b, 0, 16);
  for (const [magic, what] of KNOWN_BAD) if (s.startsWith(magic)) return `is really ${what}`;
  if (!subtitle && !(isVideo(b) && (!BOXES.has(s.slice(4, 8)) || await mp4StartsOk(blob, b)))) return "doesn't contain video";
  if (!subtitle && s.startsWith(ASF) && b.length >= 24) {
    const head = bin(await bytesOf(blob, 0, Math.min(Number(view(b).getBigUint64(16, true)), 8 * 2 ** 20)));
    const bad = ASF_BAD.find(([guid]) => head.includes(guid));
    if (bad) return bad[1];
  }
  if (!subtitle && s.startsWith("\x1aE\xdf\xa3")) {
    for (const at of new Set([0, Math.max(0, blob.size - 2 ** 20)])) {
      const name = attachedProgram(await bytesOf(blob, at, 2 ** 20));
      if (name) return `has a program or archive attached (${name})`;
    }
  }
  const inside = (hidden ?? await findHidden(blob, { onProgress }))[0];
  if (inside) return `has a ${inside.what} hidden inside, at byte ${inside.offset.toLocaleString("en-US")}`;
  if (!subtitle) return null;
  if (ext === ".sup") return s.startsWith("PG") ? null : "doesn't contain subtitles";
  if (ext === ".sub" && s.startsWith("\0\0\x01\xba")) return null;
  const t = subtitleText(b);
  const full = subtitleText(await bytesOf(blob, 0, 65536 + 16 * 2 ** 20)) || t;
  if (full && webCode(full)) return "contains web page code";
  if (full && (ext === ".srt" ? otherText(full, 12, 1000) : ext === ".vtt" && otherText(full, 40, 4000))) return "has a block of text that isn't subtitles";
  return t && SUBTITLE[ext].test(t) ? null : "doesn't contain subtitles";
}

// ------------------------------------------------------------------ the model (Magika's own input rules)
const SPACE = new Set([9, 10, 11, 12, 13, 32]);

export async function features(blob, c) {
  const n = Math.min(c.block_size, blob.size), out = new Int32Array(c.beg_size + c.end_size).fill(c.padding_token);
  const head = await bytesOf(blob, 0, n), tail = await bytesOf(blob, blob.size - n, n);
  let a = 0, z = n;
  while (a < n && SPACE.has(head[a])) a++;
  while (z > 0 && SPACE.has(tail[z - 1])) z--;
  out.set(head.subarray(a, a + c.beg_size), 0);
  const end = tail.subarray(Math.max(0, z - c.end_size), z);
  out.set(end, out.length - end.length);
  return { input: out, enough: n - a >= c.min_file_size_for_dl, head };
}

/** ort: the onnxruntime-web (or onnxruntime-node) module. model: "model_fp16.onnx" (default) or "model_int8.onnx". */
export async function load(ort, { model = "model_fp16.onnx", modelUrl = "./" + model, configUrl = "./config.json", session: options } = {}) {
  const c = JSON.parse(new TextDecoder().decode(await local(configUrl)));
  const session = await ort.InferenceSession.create(await local(modelUrl), options);
  const text = new Set(c.text_labels);

  async function identify(blob) {
    if (!blob.size) return { label: "empty", score: 1 };
    const f = blob.size >= c.min_file_size_for_dl ? await features(blob, c) : { head: await bytesOf(blob, 0, blob.size) };
    if (!f.enough) {
      try { new TextDecoder("utf-8", { fatal: true }).decode(f.head); return { label: "txt", score: 1 }; }
      catch { return { label: "unknown", score: 1 }; }
    }
    const p = (await session.run({ bytes: new ort.Tensor("int32", f.input, [1, f.input.length]) })).target_label.data;
    let k = 0;
    for (let i = 1; i < p.length; i++) if (p[i] > p[k]) k = i;
    const raw = c.labels[k], label = c.overwrite_map[raw] ?? raw;
    if (p[k] >= (c.thresholds[raw] ?? c.medium_confidence_threshold)) return { label, score: p[k] };
    return { label: text.has(label) ? "txt" : "unknown", score: p[k] };
  }

  /** Everything together. The extension comes from the file's name, or pass { name } for a plain Blob. */
  async function check(file, { name, allowed = MEDIA, onProgress } = {}) {
    const blob = typeof file === "string" ? await (await import("node:fs")).openAsBlob(file) : file;
    const ext = /\.[^./\\]*$/.exec(name ?? (typeof file === "string" ? file : file.name ?? ""))?.[0].toLowerCase() ?? "";
    const { label, score } = await identify(blob), hidden = await findHidden(blob, { onProgress });
    let reason;
    if (VIDEO_EXT.has(ext) || SUBTITLE_EXT.has(ext)) reason = await problem(blob, ext, { hidden });
    else if (hidden.length) {
      const { offset, what } = hidden[0];
      reason = offset ? `has a ${what} hidden inside, at byte ${offset.toLocaleString("en-US")}` : `is a ${what}`;
    } else if (!allowed.has(label)) reason = `not confirmed as media (looks like: ${label})`;
    else if ((label === "srt" || label === "vtt") && webCode(bin(await bytesOf(blob, 0, 16 * 2 ** 20)).replaceAll("\0", ""))) reason = "contains web page code";
    if (!reason && score >= 0.9 && RUNS.has(label)) reason = `looks like something that runs (${label})`;
    const s = await suspectBlob(blob, (name ?? (typeof file === "string" ? file : file.name ?? "")).split(/[/\\]/).pop());
    if (s.level === "suspected") reason = `suspected malware: ${s.signs[0].why}` + (reason ? ` (${reason})` : "");
    return { ok: !reason, label, score, hidden, reason: reason || "clean", risk: s.level, signs: s.signs };
  }
  return { check, identify };
}
