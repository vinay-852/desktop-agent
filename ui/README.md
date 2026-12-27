# ui/

The desktop UI for Lumi, built from the design document in
`../attachments/TRANSCRIPT.md` (transcribed page by page; the original PDF
photos are the zips next to it).

Everything the UI needs lives in this folder, and all of it is committed. The
product is local-first and must work with **no network at runtime**, so there is
no CDN link, no icon package and no `npm install` anywhere in this tree.

```
ui/
├── assets/          icons, brand, tokens, fonts, illustrations
└── README.md
```

The app shell, screens and components will sit alongside `assets/` as they are
built — see `assets/README.md` for what is already supplied.

## Serving it

The backend serves the API explorer at `/` from
`src/desktop_assistant/api/docs.py`, which inlines its HTML and CSS into a Python
string so it needs no files at all. Once the real UI lands, that string should be
replaced by files from this folder, mounted as static content on the loopback
server.

Two things to watch when that happens:

- **Packaging.** `[tool.hatch.build.targets.wheel]` only ships
  `src/desktop_assistant`, so anything served from `ui/` has to be added to the
  wheel or read relative to the repository root. The current layout assumes the
  latter; move `ui/` under the package if the UI should ship with a wheel.
- **No external hosts.** The "Motion & Performance Budgets" page requires
  *"Requests to other hosts: none (automated test)"*. Keep fonts, icons and
  stylesheets local, and add that test when the shell exists.

## What is real and what is reconstructed

| Item | Status |
| --- | --- |
| `assets/icons/` | **Exact** — the document's 79 Lucide names, 1.5 px stroke, pinned to Lucide 0.577.0 |
| `assets/brand/` | **Recreated by hand** from screenshots; colours sampled, geometry traced |
| `assets/tokens/tokens.css` | **Partly reconstructed** — layout, spacing, radius, type and motion are from the document; the colour block is inferred |
| `assets/illustrations/` | **Missing** — named in the document but never shown clearly enough to recover |
| `assets/fonts/` | **Missing** — the document says "one font" without naming it |

Replace the reconstructed pieces when the real asset pack turns up; the
documented filenames and token names are there to match against.
