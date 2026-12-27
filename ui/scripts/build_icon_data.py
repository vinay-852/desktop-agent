"""Turn the vendored Lucide SVGs into one TypeScript data module.

The icons are inlined rather than fetched: an icon then inherits currentColor,
needs no request, and cannot 404. Run from ui/:

    python3 scripts/build_icon_data.py
"""

from __future__ import annotations

import pathlib
import re

ICONS_DIR = pathlib.Path("assets/icons")
OUT = pathlib.Path("src/components/iconData.ts")


def circle_path(cx: str, cy: str, r: str) -> str:
    """An <circle> as path data, so every icon is a list of <path> elements."""
    x, y, radius = float(cx), float(cy), float(r)
    d = 2 * radius
    return f"M{x} {y}m-{radius},0a{radius},{radius} 0,1,0 {d},0a{radius},{radius} 0,1,0 -{d},0"


def rect_path(attrs: dict[str, str]) -> str | None:
    width = attrs.get("width", "0")
    if width == "24" and attrs.get("height") == "24":
        return None  # the app tile behind the mark, not part of the glyph
    x, y = attrs.get("x", "0"), attrs.get("y", "0")
    w, h = width, attrs.get("height", "0")
    return f"M{x} {y}h{w}v{h}h-{w}z"


def illustrations() -> dict[str, str]:
    """The illustration SVGs, inlined as inner markup for the same reasons."""
    found: dict[str, str] = {}
    folder = pathlib.Path("assets/illustrations")
    if not folder.exists():
        return found
    for svg in sorted(folder.glob("*.svg")):
        text = svg.read_text(encoding="utf-8")
        inner = text.split(">", 1)[1].rsplit("</svg>", 1)[0]
        found[svg.stem] = " ".join(inner.split())
    return found


def main() -> None:
    icons: dict[str, list[str]] = {}
    for svg in sorted(ICONS_DIR.glob("*.svg")):
        text = svg.read_text(encoding="utf-8")
        paths: list[str] = re.findall(r'<path d="([^"]+)"', text)
        for cx, cy, r in re.findall(r'<circle cx="([^"]+)" cy="([^"]+)" r="([^"]+)"', text):
            paths.append(circle_path(cx, cy, r))
        for raw in re.findall(r"<rect ([^/]+)/>", text):
            converted = rect_path(dict(re.findall(r'(\w+)="([^"]+)"', raw)))
            if converted:
                paths.append(converted)
        if paths:
            icons[svg.stem] = paths

    lines = [
        "// Generated from ui/assets/icons by scripts/build_icon_data.py.",
        "// Do not edit by hand; re-run the script instead.",
        "export const ICONS = {",
    ]
    for name, paths in icons.items():
        # Every Lucide name has a hyphen, so every key is quoted.
        key = f'"{name}"'
        lines.append(f"  {key}: [")
        lines.extend(f'    "{d}",' for d in paths)
        lines.append("  ],")
    lines.append("} as const;")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT} with {len(icons)} icons")

    art = illustrations()
    out = [
        "// Generated from ui/assets/illustrations by scripts/build_icon_data.py.",
        "// Do not edit by hand; re-run the script instead.",
        "export const ILLUSTRATIONS = {",
    ]
    for name, inner in art.items():
        escaped = inner.replace('"', '\\"')
        out.append(f'  "{name}": "{escaped}",')
    out.append("} as const;")
    pathlib.Path("src/components/illustrationData.ts").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote src/components/illustrationData.ts with {len(art)} illustrations")


if __name__ == "__main__":
    main()
