# Lumi assets

UI assets for the Lumi design described in `../../attachments/TRANSCRIPT.md`.
Everything here is committed, so the app needs **no network and no icon package
at runtime** — SVGs are imported directly.

```
ui/assets/
├── icons/            79 SVGs, Lucide, 24 px, 1.5 px stroke
├── icons.json        name -> Lucide source mapping
├── brand/            logo mark, full lockup, favicons
├── fonts/            vendored webfonts (empty — see below)
├── illustrations/    empty — see below
├── tokens/tokens.css light + dark design tokens
├── build_icons.py    regenerates icons/ from a Lucide checkout
└── LICENSE           Lucide ISC/MIT licence (icons only)
```

## icons/

The design document's "Icons & Motion" page lists 79 icons "from the asset
pack", Lucide at a 1.5 px stroke. They were pulled from Lucide **0.577.0**
(the last 0.x release, whose names match the document) and rewritten to a
1.5 px stroke — Lucide ships them at 2 px.

Names follow the document, so `icons/circle-help.svg` is Lucide's
`circle-question-mark`. The full mapping is in `icons.json`.

To rebuild from a different Lucide release:

```sh
curl -L https://github.com/lucide-icons/lucide/archive/refs/tags/0.577.0.tar.gz \
  | tar xz lucide-0.577.0/icons lucide-0.577.0/LICENSE
python3 ui/assets/build_icons.py --lucide-dir lucide-0.577.0/icons
```

The script fails loudly if a name is missing, rather than silently shipping a
partial set.

## brand/

The logo is **not** in any icon library — it was recreated by hand from the
screenshots. The mark is a mint squircle (`#88FFFE`, radius 17/64) with a teal
(`#28D1CD`) stroked four-point sparkle, a small `+` at the top right and a small
ring at the bottom left.

| File | Size | Use |
| --- | --- | --- |
| `logo-mark.svg` | 64 | app icon, anywhere the mark alone |
| `logo-full.svg` | 200×64 | mark + "Lumi" wordmark |
| `logo-mark@2x.png` | 128 | raster mark |
| `logo-full@2x.png` | 400×128 | raster lockup |
| `favicon.png` | 64 | browser tab |
| `favicon.ico` | 16–256 | Windows/legacy tab |
| `apple-touch-icon.png` | 180 | iOS home screen |

`logo-full.svg` sets the wordmark in Montserrat 500, which is what the render
was made with. Swap the `font-family` if the real brand font is different; the
mark itself is font-independent.

## illustrations/

Empty on purpose. The document lists 11 illustrations
(`ill-empty-list`, `ill-empty-search`, `ill-empty-inbox`,
`ill-empty-notifications`, `ill-offline`, `ill-error`, `ill-conflict`,
`ill-blocked`, `ill-not-found`, `ill-success`, `ill-no-folder`) but only ever
shows them small and blurred inside the PDF page photos — they can't be
recovered from the screenshots. Drop the real files in here under those names;
nothing else needs to change.

## tokens/tokens.css

Also reconstructed: the document references `tokens.css` in "light and dark" but
never shows it. Values are taken from the document where it states them
(spacing 4 px grid, radius 6/8/10/12/16, rail 218/200/64, top bar 54, content
padding 18×22, gap 16, row heights, the type scale, the motion tokens) and
sampled or inferred for colour. The colour block in particular should be
replaced with the real `tokens.css` if it turns up.

## fonts/

Empty. The design document says "one font" but never names it; `logo-full.svg`
and the tokens currently reference Montserrat, which is a guess based on the
logo. The app must work offline, so the real webfont should be **vendored here**
as `.woff2` with an `@font-face` rule rather than loaded from a CDN. Until then,
`--font-sans` falls back to the system UI font.
