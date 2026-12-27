"""Build the Lumi icon set from Lucide.

The design document (attachments/TRANSCRIPT.md, "Icons & Motion") lists 79 icons
from Lucide at a 1.5 px stroke. This script copies exactly those icons out of a
pinned Lucide release, normalises the stroke width, and records the name mapping.

Run once, then commit the output. The app never needs the network or Lucide.

    python3 ui/assets/build_icons.py --lucide-dir /path/to/lucide-0.577.0/icons

Download the source with:

    curl -L https://github.com/lucide-icons/lucide/archive/refs/tags/0.577.0.tar.gz \\
      | tar xz lucide-0.577.0/icons lucide-0.577.0/LICENSE
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

# The 79 names from the design document, in document order.
ICON_NAMES = """
arrow-left arrow-right badge-check bell-ring book-open bot brain calendar calendar-clock calendar-plus
chart-line check chevron-down chevron-left chevron-right circle-alert circle-check circle-help circle-x clock
coins copy cpu download eye file-text folder folder-lock folder-open git-branch
hand history inbox info key-round keyboard link list-checks loader lock
merge message-square paperclip pause pencil play plug plus presentation puzzle
redo-2 refresh-cw repeat rotate-ccw route scroll-text search send server settings
shield-alert shield-check sliders-horizontal sparkles square sticky-note tag timer trash-2 triangle-alert
undo-2 upload user users webhook wifi-off workflow wrench x
""".split()

# Document name -> Lucide file name, where the doc uses an older alias.
LUCIDE_SOURCE = {
    "circle-help": "circle-question-mark",
}

STROKE_WIDTH = "1.5"

HERE = Path(__file__).resolve().parent
ICONS_DIR = HERE / "icons"
MANIFEST = HERE / "icons.json"


def normalise(svg: str) -> str:
    """Set the stroke width and drop the trailing slash that Lucide emits."""
    svg = re.sub(r'stroke-width="[^"]*"', f'stroke-width="{STROKE_WIDTH}"', svg)
    return svg.replace(" />", "/>")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lucide-dir", required=True, type=Path)
    args = parser.parse_args()

    source: Path = args.lucide_dir
    if not source.is_dir():
        raise SystemExit(f"not a directory: {source}")

    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    missing: list[str] = []
    manifest: dict[str, dict[str, str]] = {}

    for name in ICON_NAMES:
        lucide_name = LUCIDE_SOURCE.get(name, name)
        svg_path = source / f"{lucide_name}.svg"
        if not svg_path.exists():
            missing.append(name)
            continue
        (ICONS_DIR / f"{name}.svg").write_text(
            normalise(svg_path.read_text(encoding="utf-8")), encoding="utf-8"
        )
        entry = {"lucide": lucide_name, "file": f"icons/{name}.svg"}
        if lucide_name != name:
            entry["alias_of"] = name
        manifest[name] = entry

    if missing:
        raise SystemExit(f"missing from Lucide: {', '.join(missing)}")

    MANIFEST.write_text(
        json.dumps(
            {
                "source": "lucide",
                "version": "0.577.0",
                "license": "ISC",
                "stroke_width": float(STROKE_WIDTH),
                "size": 24,
                "count": len(manifest),
                "icons": manifest,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    license_src = source.parent / "LICENSE"
    if license_src.exists():
        shutil.copyfile(license_src, HERE / "LICENSE")

    print(f"wrote {len(manifest)} icons to {ICONS_DIR}")


if __name__ == "__main__":
    main()
