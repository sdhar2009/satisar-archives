/**
 * Architecture audit for static/css/globals.css
 *
 * Reports the three invariants the Prakasha/Vimarsha refactor promises:
 *   1. every colour that is not a token definition lives behind a var()
 *   2. every spacing declaration sits on a 4px multiple
 *   3. !important is confined to a known, justifyable set
 *
 * Run:  node tools/audit_tokens.mjs [path/to/globals.css]
 *
 * Exits non-zero if any invariant is broken, so it works as a gate in CI.
 * The optional path exists so the audit can be proved against a deliberately
 * broken copy — a checker that cannot fail is not evidence.
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const cssPath = process.argv[2]
  ? resolve(process.argv[2])
  : join(here, "..", "static", "css", "globals.css");
const css = readFileSync(cssPath, "utf8").replace(/\r\n/g, "\n");

/* ---- strip comments and string literals so they cannot false-positive ---- */
function stripComments(text) {
  return text.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, " "));
}
const code = stripComments(css);
const lines = code.split("\n");

/* ---- locate the two token blocks ------------------------------------- */
const tokenRanges = [];
let depth = 0;
let blockStart = null;
let selector = "";
for (let i = 0; i < lines.length; i++) {
  const line = lines[i];
  if (blockStart === null) {
    const m = /^\s*(:root\b[^{]*|\[data-theme="dark"\])\s*\{\s*$/.exec(line);
    if (m) {
      blockStart = i;
      selector = m[1].trim();
      depth = 1;
    }
    continue;
  }
  depth += (line.match(/\{/g) || []).length;
  depth -= (line.match(/\}/g) || []).length;
  if (depth <= 0) {
    tokenRanges.push({ selector, start: blockStart, end: i });
    blockStart = null;
  }
}

const inTokens = (idx) =>
  tokenRanges.some((r) => idx >= r.start && idx <= r.end);

console.log("token blocks:");
for (const r of tokenRanges) {
  console.log(`  ${r.selector}  lines ${r.start + 1}-${r.end + 1}`);
}

/* ---- 1. hardcoded colours outside the token blocks -------------------- */
const COLOR_LITERAL = /#[0-9a-fA-F]{3,8}\b|\brgba?\s*\(|\bhsla?\s*\(/g;
const COLOR_KEYWORD =
  /(?:^|[^a-z-])(white|black|red|blue|green|gray|grey|silver|navy|teal|olive|maroon|aqua|fuchsia|lime|orange|yellow|purple|brown|pink)(?![a-z-])/g;

const literalHits = [];
const keywordHits = [];

lines.forEach((line, i) => {
  if (inTokens(i)) return;
  if (/^\s*(color-scheme|--)/.test(line)) return;
  let m;
  COLOR_LITERAL.lastIndex = 0;
  while ((m = COLOR_LITERAL.exec(line))) {
    // a literal inside a var() fallback is still a literal
    literalHits.push({ line: i + 1, text: line.trim().slice(0, 110) });
    break;
  }
  COLOR_KEYWORD.lastIndex = 0;
  if (COLOR_KEYWORD.test(line)) {
    keywordHits.push({ line: i + 1, text: line.trim().slice(0, 110) });
  }
});

console.log(`\n[1] colour literals outside token blocks: ${literalHits.length}`);
literalHits.forEach((h) => console.log(`    L${h.line}: ${h.text}`));
console.log(`[1] colour KEYWORDS outside token blocks: ${keywordHits.length}`);
keywordHits.forEach((h) => console.log(`    L${h.line}: ${h.text}`));

/* ---- 2. spacing on the 4px grid -------------------------------------- */
const SPACING = [
  "padding",
  "padding-top",
  "padding-right",
  "padding-bottom",
  "padding-left",
  "padding-inline",
  "padding-block",
  "margin",
  "margin-top",
  "margin-right",
  "margin-bottom",
  "margin-left",
  "gap",
  "row-gap",
  "column-gap",
];

const spacingRe = new RegExp(
  `(?:^|[;{\\s])(${SPACING.join("|")})\\s*:\\s*([^;}]+)`,
  "g",
);

let checked = 0;
let onGrid = 0;
let skipped = 0;
const offGrid = [];
let mm;
while ((mm = spacingRe.exec(code))) {
  const value = mm[2].trim();
  if (/var\(|calc\(|auto|%|[a-z]*em|[a-z]*rem|vw|vh|fr|ch|:/i.test(value)) {
    skipped++;
    continue;
  }
  const px = value.match(/-?\d*\.?\d+px/g);
  if (!px) {
    skipped++;
    continue;
  }
  checked++;
  const bad = px.filter((n) => Math.abs(parseFloat(n)) % 4 !== 0);
  if (bad.length === 0) onGrid++;
  else offGrid.push(`${mm[1]}: ${value}`);
}

console.log(
  `\n[2] spacing declarations: ${checked} checked, ${onGrid} on 4px grid, ${offGrid.length} off-grid, ${skipped} skipped (var/calc/em/rem/%)`,
);
offGrid.forEach((o) => console.log(`    OFF-GRID  ${o}`));

/* ---- 3. !important ---------------------------------------------------- */
const bang = [];
lines.forEach((line, i) => {
  if (line.includes("!important")) bang.push(`L${i + 1}: ${line.trim()}`);
});
console.log(`\n[3] !important occurrences: ${bang.length}`);
bang.forEach((b) => console.log(`    ${b}`));

/* ---- verdict ---------------------------------------------------------- */
/* The baseline of 7 !important is the justified set: the reduced-motion
   overrides and [hidden]. More than that means someone reached for a
   suppression instead of ordering the cascade. */
const IMPORTS_BASELINE = 7;
const failures = [];
if (literalHits.length) failures.push(`${literalHits.length} colour literal(s) below the token layer`);
if (keywordHits.length) failures.push(`${keywordHits.length} colour keyword(s) below the token layer`);
if (offGrid.length) failures.push(`${offGrid.length} spacing declaration(s) off the 4px grid`);
if (bang.length > IMPORTS_BASELINE) failures.push(`${bang.length} !important (baseline ${IMPORTS_BASELINE})`);

if (failures.length) {
  console.log(`\nFAIL\n  - ${failures.join("\n  - ")}`);
  process.exitCode = 1;
} else {
  console.log(
    `\nPASS  0 colour literals, 0 colour keywords, ${onGrid}/${checked} spacing on grid, ${bang.length}/${IMPORTS_BASELINE} !important`,
  );
}
