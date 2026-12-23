"""Shared shell assembly, brand asset inlining, and screener validation helpers."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

WIDGET_SHELLS: dict[str, str] = {
    "finorm-compare": "finorm-compare-shell.html",
    "finorm-financial-compare": "finorm-compare-shell.html",
    "a-share-recap": "a-share-recap-shell.html",
    "stock-screener": "stock-screener-shell.html",
    "wenshu-screener": "stock-screener-shell.html",
}

SCREENER_MAX_ROWS = 500

BASE_CSS_MARKER = "/* __ZLT_WIDGET_BASE_CSS__ */"
RUNTIME_JS_MARKER = "/* __ZLT_WIDGET_RUNTIME_JS__ */"
WORDMARK_MARKER = '"__ZLT_WORDMARK_DATA_URI__"'
GLYPH_MARKER = '"__ZLT_GLYPH_DATA_URI__"'
LEFTOVER_MARKER_RE = re.compile(r"__ZLT_[A-Z0-9_]+__")


def load_brand_assets(assets_dir: Path) -> dict[str, str]:
    brand_path = assets_dir / "widget-brand.json"
    if not brand_path.is_file():
        raise FileNotFoundError(f"Brand asset manifest not found: {brand_path}")
    raw = json.loads(brand_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("widget-brand.json must be a JSON object.")
    wordmark = str(raw.get("wordmarkDataUri") or "").strip()
    glyph = str(raw.get("glyphDataUri") or "").strip()
    if not wordmark.startswith("data:image/png;base64,") or not glyph.startswith("data:image/png;base64,"):
        raise ValueError("widget-brand.json must provide valid PNG data URIs for wordmarkDataUri and glyphDataUri.")
    return {"wordmarkDataUri": wordmark, "glyphDataUri": glyph}


def assemble_shell_html(shell_path: Path, assets_dir: Path) -> str:
    """Expand shared base CSS, runtime JS, and official brand data URIs into a single offline HTML."""
    html = shell_path.read_text(encoding="utf-8")

    if BASE_CSS_MARKER in html:
        base_css_path = assets_dir / "widget-base.css"
        if not base_css_path.is_file():
            raise FileNotFoundError(f"Shared widget base CSS not found: {base_css_path}")
        html = html.replace(BASE_CSS_MARKER, base_css_path.read_text(encoding="utf-8").strip())

    if RUNTIME_JS_MARKER in html:
        runtime_js_path = assets_dir / "widget-runtime.js"
        if not runtime_js_path.is_file():
            raise FileNotFoundError(f"Shared widget runtime JS not found: {runtime_js_path}")
        html = html.replace(RUNTIME_JS_MARKER, runtime_js_path.read_text(encoding="utf-8").strip())

    if WORDMARK_MARKER in html or GLYPH_MARKER in html:
        brand = load_brand_assets(assets_dir)
        html = html.replace(WORDMARK_MARKER, json.dumps(brand["wordmarkDataUri"]))
        html = html.replace(GLYPH_MARKER, json.dumps(brand["glyphDataUri"]))

    leftover = LEFTOVER_MARKER_RE.findall(html)
    if leftover:
        raise ValueError(f"Unresolved shell assembly markers in {shell_path.name}: {', '.join(sorted(set(leftover)))}")
    return html


def validate_screener_data(data: dict[str, Any]) -> None:
    rows = data.get("rows")
    if rows is not None and (not isinstance(rows, list) or len(rows) > SCREENER_MAX_ROWS):
        raise ValueError(
            f"Screener widget 'rows' must be an array of at most {SCREENER_MAX_ROWS} items; "
            "truncate and set truncation.isTruncated=true."
        )
    funnel = data.get("funnel")
    if funnel is None:
        return
    if not isinstance(funnel, list):
        raise ValueError("Screener widget 'funnel' must be a JSON array.")
    prev: int | None = None
    for idx, step in enumerate(funnel):
        count = step.get("count") if isinstance(step, dict) else None
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"Screener funnel item #{idx} 'count' must be a non-negative integer.")
        if prev is not None and count > prev:
            raise ValueError(
                f"Screener funnel counts must be monotonically non-increasing (step #{idx}: {count} > {prev})."
            )
        prev = count
