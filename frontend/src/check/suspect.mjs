// Does this script look like malware? Static checks only: the file is read, never run. Browser and Node 20+.
//   import { suspectText } from "./suspect.mjs";
//   suspectText(source, "mod.js")      // { level: "no signs" | "caution" | "suspected", score, signs: [{ id, points, why }] }
// The name and text rules of suspect.py. The checks inside Windows programs, shortcuts and Office files are Python only.
import R from "./suspect_rules.mjs";

const RULES = R.rules.map((r) => ({ ...r, all: r.all.map((p) => new RegExp(p, "i")) }));
const RUNS = "exe|scr|com|pif|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|lnk|msi";
const SAFE = "pdf|docx?|xlsx?|pptx?|txt|jpe?g|png|gif|mp[34]|mkv|avi|srt|wav|zip|vpk|bsp|vtf|mdl";
const DOUBLE = new RegExp(`\\.(${SAFE})\\s*\\.(${RUNS})$`, "i"), PADDED = new RegExp(`\\s{8,}\\.(${RUNS})$`, "i");

export function suspectText(text, name = "") {
  const signs = [], add = (id, points, why) => signs.push({ id, points, why });
  if (/[\u202a-\u202e\u2066-\u2069]/.test(name)) add("reversed-name", 10, "uses hidden characters to disguise its name");
  if (DOUBLE.test(name)) add("double-extension", 7, "pretends to be a document or media file by name");
  if (PADDED.test(name)) add("padded-name", 7, "pushes its real extension out of view");
  for (const { id, points, why, all } of RULES) if (all.every((p) => p.test(text))) add(id, points, why);
  if (new Set(text.match(/\b_0x[0-9a-f]{4,6}\b/g)).size >= 20) add("js-scrambled", 5, "JavaScript names are scrambled to hide what it does");
  const score = signs.reduce((a, s) => a + s.points, 0);
  return { level: score >= R.suspected ? "suspected" : score >= R.caution ? "caution" : "no signs", score, signs };
}

/** The same for a File or Blob. Programs and other binary files only have their name checked. */
export async function suspectBlob(blob, name = blob.name ?? "") {
  const b = new Uint8Array(await blob.slice(0, 8 * 2 ** 20).arrayBuffer()), pdf = b[0] === 0x25 && b[1] === 0x50 && b[2] === 0x44 && b[3] === 0x46 && b[4] === 0x2d;
  const wide = b[0] === 0xff && b[1] === 0xfe ? "utf-16le" : b[0] === 0xfe && b[1] === 0xff ? "utf-16be" : "";
  const binary = (b[0] === 0x4d && b[1] === 0x5a) || (b[0] === 0x50 && b[1] === 0x4b && b[2] === 3 && b[3] === 4) || (!pdf && !wide && b.subarray(0, 4096).includes(0));
  return suspectText(binary ? "" : new TextDecoder(wide || "utf-8", { ignoreBOM: true }).decode(b), name);
}
