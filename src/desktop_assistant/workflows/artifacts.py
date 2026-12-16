"""Self-contained artifacts: presentation HTML with inline charts, and email drafts.

The page is rendered by Jinja2 with autoescaping on, so slide text cannot inject markup.
A presentation is one HTML file with inline CSS and SVG, so it opens from the file
system with no network, no fonts to fetch and no build step.
"""

from __future__ import annotations

import html
import re
from typing import Any

from jinja2 import Environment

TEMPLATES: dict[str, dict[str, str]] = {
    "minimal": {
        "background": "#ffffff",
        "foreground": "#1b1f24",
        "accent": "#1f6feb",
        "font": "ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif",
    },
    "bold": {
        "background": "#101418",
        "foreground": "#f4f7fb",
        "accent": "#ff5c5c",
        "font": "ui-sans-serif, system-ui, sans-serif",
    },
    "classic": {
        "background": "#fbf8f1",
        "foreground": "#2b2a26",
        "accent": "#7a5c2e",
        "font": "Georgia, 'Times New Roman', serif",
    },
}

_TEMPLATE = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }}</title>
<style>
  :root {
    --bg: {{ palette.background }};
    --fg: {{ palette.foreground }};
    --accent: {{ palette.accent }};
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--fg);
         font-family: {{ palette.font }}; }
  header { padding: 4rem 3rem 2rem; border-bottom: 4px solid var(--accent); }
  header h1 { margin: 0; font-size: 2.6rem; line-height: 1.15; }
  header p { opacity: .7; margin-top: .75rem; }
  main { display: grid; gap: 2rem; padding: 2rem 3rem 4rem; }
  .slide { border: 1px solid color-mix(in srgb, var(--fg) 15%, transparent);
           border-radius: 12px; padding: 1.5rem 1.75rem; }
  .slide h2 { margin-top: 0; color: var(--accent); }
  ul { line-height: 1.6; padding-left: 1.2rem; }
  .notes { opacity: .65; font-size: .9rem; }
  footer { padding: 1.5rem 3rem; opacity: .55; font-size: .85rem; }
  @media print { body { background: #fff; color: #000; }
                 .slide { break-inside: avoid; } }
</style>
</head>
<body>
<header>
  <h1>{{ title }}</h1>
  <p>{{ subtitle }}</p>
</header>
<main>
{% for slide in slides %}
  <section class="slide">
    <h2>{{ slide.title }}</h2>
    <ul>{% for bullet in slide.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>
    {{ slide.chart_html|safe }}
    {% if slide.notes %}<p class="notes">{{ slide.notes }}</p>{% endif %}
  </section>
{% endfor %}
</main>
<footer>{{ footer }}</footer>
</body>
</html>
"""

_ENVIRONMENT = Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True)
_TEMPLATE_COMPILED = _ENVIRONMENT.from_string(_TEMPLATE)


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:60] or "presentation"


def bar_chart(labels: list[str], values: list[float], accent: str) -> str:
    """Return a small inline SVG bar chart, or an empty string when there is no data."""
    if not labels or not values:
        return ""
    width, height, padding = 520, 220, 28
    maximum = max(values) or 1.0
    bar_width = (width - padding * 2) / max(len(values), 1) * 0.6
    gap = (width - padding * 2) / max(len(values), 1)
    bars: list[str] = []
    for index, (label, value) in enumerate(zip(labels, values, strict=False)):
        bar_height = (height - padding * 2) * (float(value) / maximum)
        x = padding + index * gap + (gap - bar_width) / 2
        y = height - padding - bar_height
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
            f'height="{bar_height:.1f}" fill="{accent}" rx="4"/>'
        )
        bars.append(
            f'<text x="{x + bar_width / 2:.1f}" y="{height - padding + 16}" '
            f'font-size="11" text-anchor="middle" fill="currentColor">'
            f"{html.escape(str(label))[:12]}</text>"
        )
        bars.append(
            f'<text x="{x + bar_width / 2:.1f}" y="{y - 6:.1f}" font-size="11" '
            f'text-anchor="middle" fill="currentColor">{value:g}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="220" '
        f'role="img" aria-label="bar chart">{"".join(bars)}</svg>'
    )


def _chart_html(slide: dict[str, Any], accent: str) -> str:
    chart = slide.get("chart") or {}
    if not isinstance(chart, dict) or not chart.get("labels") or not chart.get("values"):
        return ""
    try:
        values = [float(value) for value in chart["values"]]
    except (TypeError, ValueError):
        return ""
    return bar_chart([str(label) for label in chart["labels"]], values, accent)


def render_presentation(
    title: str,
    slides: list[dict[str, object]],
    *,
    template: str = "minimal",
    brand_name: str = "",
) -> str:
    """Render a single self-contained HTML file."""
    palette = TEMPLATES.get(template, TEMPLATES["minimal"])
    context_slides = [
        {
            "title": str(slide.get("title", f"Slide {index}")),
            "bullets": [str(item) for item in slide.get("bullets") or []],
            "chart_html": _chart_html(slide, palette["accent"]),
            "notes": slide.get("notes"),
        }
        for index, slide in enumerate(slides, start=1)
    ]
    return _TEMPLATE_COMPILED.render(
        title=title,
        subtitle=brand_name or "Generated locally",
        footer=brand_name or title,
        palette=palette,
        slides=context_slides,
    )


def render_email_draft(subject: str, body: str, warnings: list[str]) -> str:
    """Render a plain-text reply draft with its warnings, never a sent message."""
    lines = [f"Subject: {subject}", "", body.strip(), ""]
    if warnings:
        lines.append("Please review before sending:")
        lines.extend(f"- {warning}" for warning in warnings)
    return "\n".join(lines)
