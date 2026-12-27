# UI gap analysis against the design pages

**`attachments/TRANSCRIPT.md` is the source of truth.** This file lists, page by page, what the
design specifies and what the UI does today. It exists so the remaining work is visible rather than
assumed.

Legend: **✅ built** · **◐ partial** · **✗ missing**

---

## Part II — Design system

| Page | Requirement | State | Note |
| --- | --- | --- | --- |
| Type | Inter, seven roles (display 28/36 700 … mono 12/20) | ◐ | One body size; the seven roles are not defined as classes |
| Spacing | 4 px grid, tokens 4–40 | ✅ | CSS variables |
| Radius | 6 / 8 / 10 / 12 / 16 | ✅ | |
| Window layout | rail 218 · top bar 54 · padding 18×22 · gap 16 · card radius 16 | ✅ | |
| Window widths | 1280+ full, 1024–1279 side panels become drawers, <1024 icon rail | ◐ | Rail resizes; **side panels do not become drawers**, they stack |
| Icons | 79 Lucide, 1.5 px stroke, sizes 14/16/18/22 | ✅ | All 79 vendored and inlined |
| Motion | instant 80 / quick 140 / base 220 / slow 320 · shimmer 1.4 s · cursor 1 s | ◐ | Tokens exist; most components use none |
| Atoms | buttons (4 variants × 4 states), inputs (6 states), badges, chips, keys | ◐ | Primary/secondary/ghost/danger exist; **loading state on buttons missing** |
| Molecules | search+filter bar, tabs, segmented, key-value, date field, pagination, form field | ◐ | Segmented and form field exist; **tabs, pagination, filter bar missing** |
| Feedback | 4 toasts, 3 banners, progress, confirm dialog, empty/error panels, skeletons | ◐ | sonner wired but **no toast is ever fired**; banners yes |
| App shell | rail with icons and count badges, top bar with title/search/Ctrl K/status/cost, one banner slot | ◐ | Icons and cost added; **count badges missing** |
| Chat blocks | bubbles, streaming cursor, tool cards, source chips, composer | ◐ | Bubbles and composer; **tool cards missing** |
| Lists | hand-built windowed list past 200 rows, job row, run timeline, diff, history row | ◐ | Diff built; **windowing not used anywhere** |
| Calendar chips | 5 chip kinds (normal, repeat, clash, zone, multi-day) | ◐ | normal/repeat/clash/moved; **multi-day spanning not drawn** |
| Charts | line with forecast band, bar-with-range, sparkline | ◐ | line and range bar; **sparkline missing** |
| Workflow kit | 8 step types, 4 link kinds, undo/redo, keyboard path | ◐ | Read-only viewer of 3 real graphs; **no builder, no undo** |

## Part III — Screens

| # | Screen | State | Missing |
| --- | --- | --- | --- |
| 01 | Connect | ✅ | three outcomes, try-this list |
| 01 | App shell | ◐ | count badges on Jobs and Approvals |
| 01 | Settings | ◐ | **Save changes has no handler** |
| 02 | Tasks list | ◐ | **checkboxes, due dates, project/sort filters, pagination footer, "143 tasks · 14 open"** |
| 02 | Notes search | ◐ | **tabs (All/Pinned/Trash), result snippets with highlighted matches** |
| 02 | Notes history | ◐ | **version list, restore, "+5 added −2 removed"** |
| 02 | List states | ✅ | six states, each with its own illustration |
| 02 | Conflicts & trash | ✗ | **trash view, combine dialog** |
| 03 | Calendar week | ◐ | **multi-day spanning, now line, month grid** |
| 03 | Event editor | ◐ | rendered but **not reachable from the calendar** |
| 03 | Files | ✅ | |
| 04 | Chat streaming | ◐ | **tool cards, cost meta line, "Show more"** |
| 04 | Chat stopped/dropped | ✅ | |
| 04 | Jobs | ◐ | **dead list tab, next-try countdown** |
| 04 | Reminders & uploads | ◐ | uploads yes; **reminders and briefing missing** |
| 05 | Assistants actions | ✗ | **tool cards with Done/Needs approval/Would do/Blocked** |
| 05 | Models | ✅ | |
| 05 | Cost | ✅ | |
| 06 | Knowledge index | ✅ | |
| 06 | Contradictions | ◐ | **only the first contradiction; no list** |
| 07 | Runs timeline | ◐ | **parallel steps not bracketed side by side; no compare table view** |
| 07 | Memory | ✅ | |
| 07 | Meeting notes | ✗ | **no screen** |
| 08 | Approval & dry run | ✅ | |
| 08 | Rules | ✗ | **no backend endpoint; screen is privacy instead** |
| 08 | Audit | ✅ | |
| 08 | Privacy | ✅ | |
| 09 | Entry point | ✅ | |
| 09 | Assistants & tools | ◐ | **plug-in and MCP lists missing** |
| 09 | Presentation & email | ◐ | sandbox yes; **email draft panel missing** |
| 09 | Workflow builder | ◐ | viewer only |
| 10 | Cost forecast | ✅ | |
| 10 | Quality & health | ◐ | health yes; **quality comparison missing** |
| 11 | Dark theme | ✅ | |
| 11 | Redlines, a11y, motion | ✅ | gates in CI |

---

## Order of work

1. Settings save handler (a button that does nothing)
2. Tasks: checkboxes, due dates, filters, pagination, counts
3. Notes: tabs, snippets, version list, restore
4. Chat: tool cards, meta line
5. Shell: count badges
6. Calendar: multi-day, now line
7. Runs: parallel grouping
8. Reminders, meeting notes, email draft
9. Rules — needs a backend endpoint first
