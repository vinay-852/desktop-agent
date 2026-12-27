// Enforce the design document's performance budgets (TRANSCRIPT.md "Motion &
// Performance Budgets"):
//   Initial JavaScript  350 KB gzip or less (other routes load on demand)
//   Requests to other hosts   none
//
// Run after `vite build`. Exits non-zero when a budget is missed, so the gate is
// a build failure rather than a number in a document.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const LIMIT_KB = 350;
const dist = "dist/assets";

const entry = readdirSync(dist).find((name) => /^index-.*\.js$/.test(name));
if (!entry) {
  console.error("no entry chunk found in dist/assets; run `vite build` first");
  process.exit(1);
}

const entryBytes = gzipSync(readFileSync(join(dist, entry))).length;
const entryKb = entryBytes / 1024;

const chunks = readdirSync(dist)
  .filter((name) => name.endsWith(".js"))
  .map((name) => ({
    name,
    kb: gzipSync(readFileSync(join(dist, name))).length / 1024,
  }))
  .sort((a, b) => b.kb - a.kb);

console.log(`initial chunk  ${entry.padEnd(28)} ${entryKb.toFixed(2)} kB gzip  (budget ${LIMIT_KB})`);
for (const chunk of chunks.slice(0, 6)) {
  if (chunk.name === entry) continue;
  console.log(`lazy chunk     ${chunk.name.padEnd(28)} ${chunk.kb.toFixed(2)} kB gzip`);
}

// A resource loaded from another host would break "requests to other hosts: none".
// A URL inside an error-message string is not a request, so only the things that
// actually fetch are checked: <script src>, <link href>, url() in CSS, and
// import() of an absolute URL.
const text = readdirSync(dist)
  .filter((name) => /\.(js|css|html)$/.test(name))
  .map((name) => readFileSync(join(dist, name), "utf8"))
  .join("\n");
const loaders = [
  /<script[^>]+src=["']([^"']+)["']/gi,
  /<link[^>]+href=["']([^"']+)["']/gi,
  /url\(\s*["']?([^"')]+)["']?\s*\)/gi,
  /import\(\s*["'](https?:\/\/[^"']+)["']\s*\)/gi,
];
const remote = [];
for (const pattern of loaders) {
  for (const match of text.matchAll(pattern)) {
    const url = match[1];
    if (/^https?:\/\//.test(url) && !/^https?:\/\/(127\.0\.0\.1|localhost)/.test(url)) {
      remote.push(url);
    }
  }
}
if (remote.length > 0) {
  console.error(`resources loaded from other hosts: ${[...new Set(remote)].join(", ")}`);
  process.exit(1);
}

if (entryKb > LIMIT_KB) {
  console.error(`initial JavaScript is ${entryKb.toFixed(2)} kB gzip, over the ${LIMIT_KB} kB budget`);
  process.exit(1);
}

const fontDir = "dist/assets/fonts";
try {
  const fonts = readdirSync(fontDir);
  console.log(`fonts          ${fonts.length} file(s) vendored, no CDN`);
} catch {
  console.log("fonts          none (system stack)");
}
void statSync;

console.log(`ok: initial ${entryKb.toFixed(2)} kB within ${LIMIT_KB} kB, no external hosts`);
