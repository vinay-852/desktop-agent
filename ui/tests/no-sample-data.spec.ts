// The design document uses invented people and projects to illustrate screens.
// None of it may ship as if it were the user's data.
import { expect, test } from "@playwright/test";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

// Names and values that belong to the design document, not to a running app.
const SAMPLE = [
  "Meera",
  "Ahmed",
  "Rohan",
  "Neha",
  "Beacon",
  "Alpha steering",
  "hello.example",
  "98765",
  "Cutover on Saturday",
];

function sources(dir: string): { file: string; text: string }[] {
  const out: { file: string; text: string }[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...sources(path));
    else if (/\.tsx?$/.test(entry.name)) out.push({ file: path, text: readFileSync(path, "utf8") });
  }
  return out;
}

test("no design-document sample data is rendered", () => {
  const offenders: string[] = [];
  for (const { file, text } of sources("src")) {
    for (const line of text.split("\n")) {
      // Comments may quote the design; rendered strings may not.
      if (/^\s*(\/\/|\*|\/\*)/.test(line)) continue;
      if (/placeholder=/.test(line)) continue; // a hint is not data
      for (const name of SAMPLE) {
        if (line.includes(name)) offenders.push(`${file}: ${name} — ${line.trim().slice(0, 60)}`);
      }
    }
  }
  expect(offenders).toEqual([]);
});
