// The entry point explains which assistants took a request and why.
//
// There is no router endpoint: the backend exposes the assistant catalogue and a
// per-assistant message call. The explanation is therefore built from the message
// itself, and the user can always correct it. This is deliberately simple keyword
// routing with the reason shown, not a hidden classifier.

import type { AssistantInfo } from "./types";

export type RoutedAssistant = { assistant: AssistantInfo; reason: string };

const SIGNALS: { assistant: string; words: RegExp; reason: string }[] = [
  { assistant: "calendar", words: /\b(calendar|meeting|sync|schedule|invite|event|thursday|friday|monday)\b/i, reason: "mentions events or scheduling" },
  { assistant: "task", words: /\b(task|todo|to-do|remind|follow[- ]?up|sort out|assign)\b/i, reason: "mentions work to be tracked" },
  { assistant: "documents", words: /\b(document|file|report|notes?|pdf|spreadsheet|budget)\b/i, reason: "asks about something in your files" },
  { assistant: "research", words: /\b(compare|contradict|disagree|across|which is right|source)\b/i, reason: "compares several sources" },
  { assistant: "table", words: /\b(csv|tsv|column|row|spreadsheet table)\b/i, reason: "asks about a table" },
  { assistant: "personal", words: /\b(prefer|remember|my week|about me)\b/i, reason: "asks about your preferences" },
];

export function route(message: string, catalogue: AssistantInfo[]): RoutedAssistant[] {
  const known = new Map(catalogue.map((item) => [item.name, item]));
  const chosen: RoutedAssistant[] = [];
  for (const signal of SIGNALS) {
    const assistant = known.get(signal.assistant);
    if (assistant && signal.words.test(message)) {
      chosen.push({ assistant, reason: `“${signal.words.exec(message)?.[0]}” ${signal.reason}` });
    }
  }
  // Two is enough: more would fan out cost without helping.
  const limited = chosen.slice(0, 2);
  if (limited.length > 0) return limited;

  const fallback = known.get("chat");
  return fallback ? [{ assistant: fallback, reason: "nothing specific matched, so general chat took it" }] : [];
}
