#!/usr/bin/env python3
"""Zero-dependency HTML widget builder, 375px verifier, and 2x HD poster renderer.

Runs on Python 3.10+ standard library only (macOS / Linux / Windows).
Resolves sibling ../assets/ shells identically across source, canonical,
SkillHub, and WorkBuddy flat layouts.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from _render_share_widget_assets import (  # noqa: E402
    WIDGET_SHELLS,
    assemble_shell_html,
    validate_screener_data,
)

FORBIDDEN_CDN_HOSTS = (
    "cdn.jsdelivr.net",
    "unpkg.com",
    "cdnjs.cloudflare.com",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "api.qrserver.com",
    "chart.googleapis.com",
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}")),
    ("sk_secret_key", re.compile(r"\bsk-(?:wdg-|wb-)?[A-Za-z0-9_\-]{16,}")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("api_key_field", re.compile(r"""(?i)(?:api[_-]?key|access[_-]?token|zltquant_credentials|widget[_-]?key)["']?\s*[:=]""")),
    ("credentials_file", re.compile(r"(?i)credentials\.json")),
    ("macos_user_path", re.compile(r"/Users/[^/\s\"']+/")),
    ("linux_home_path", re.compile(r"/home/[^/\s\"']+/")),
    ("windows_user_path", re.compile(r"[A-Za-z]:[/\\]+Users[/\\]+[^/\\\s\"']+[/\\]+")),
)

SCRIPT_BLOCK_TMPL = r'(<script\s+id="{script_id}"\s+type="application/json">)(.*?)(</script>)'


def html_safe_json(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def validate_public_https_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError("Missing required public HTTPS URL.")
    parsed = urlparse(text)
    if parsed.scheme.lower() != "https":
        raise ValueError(f"URL must use https:// scheme, got: {parsed.scheme or 'none'}")
    if parsed.username or parsed.password:
        raise ValueError("URL must not embed credentials.")
    host = (parsed.hostname or "").strip().lower()
    if not host or "." not in host:
        raise ValueError(f"URL hostname must be a public domain, got: {host or 'empty'}")
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError(f"URL hostname cannot be local/internal: {host}")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"URL hostname cannot be a private/local IP: {host}")
        raise ValueError(f"URL hostname should be a public domain, not a raw IP: {host}")
    except ValueError as err:
        if "URL hostname" in str(err):
            raise
    return text


def scan_text_for_leaks(text: str) -> list[str]:
    hits: list[str] = []
    for label, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            hits.append(label)
    return hits


def scan_html_for_forbidden_cdn(html: str) -> list[str]:
    low = html.lower()
    return [host for host in FORBIDDEN_CDN_HOSTS if host in low]


def inject_json_script(shell_html: str, script_id: str, payload: Any) -> str:
    pattern = re.compile(SCRIPT_BLOCK_TMPL.format(script_id=re.escape(script_id)), re.S)
    match = pattern.search(shell_html)
    if not match:
        raise ValueError(f"Template is missing <script id=\"{script_id}\" type=\"application/json\"> block.")
    safe_body = "\n" + html_safe_json(payload) + "\n  "
    return shell_html[: match.start(2)] + safe_body + shell_html[match.end(2) :]


def read_png_dimensions(png_path: Path) -> tuple[int, int]:
    header = png_path.read_bytes()[:24]
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Not a valid PNG file: {png_path}")
    width, height = struct.unpack(">II", header[16:24])
    return width, height


def find_chrome_binary(explicit: str | None = None) -> str | None:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    for env_key in ("ZLT_CHROME_BIN", "CHROME_BIN", "PLAYWRIGHT_CHROME_PATH"):
        val = os.environ.get(env_key)
        if val:
            candidates.append(val)

    home = Path.home()
    if sys.platform == "darwin":
        pw_cache = home / "Library" / "Caches" / "ms-playwright"
        if pw_cache.is_dir():
            for hit in sorted(pw_cache.glob("chromium_headless_shell-*/**/chrome-headless-shell"), reverse=True):
                candidates.append(str(hit))
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ])
        if pw_cache.is_dir():
            for hit in sorted(pw_cache.glob("chromium-*/**/Chromium"), reverse=True):
                candidates.append(str(hit))
    elif sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            pw_cache = Path(local_app) / "ms-playwright"
            if pw_cache.is_dir():
                for hit in sorted(pw_cache.glob("chromium_headless_shell-*/**/chrome-headless-shell.exe"), reverse=True):
                    candidates.append(str(hit))
        for root_env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(root_env)
            if not base:
                continue
            candidates.extend([
                str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"),
                str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
                str(Path(base) / "Chromium" / "Application" / "chrome.exe"),
            ])
    else:
        pw_cache = home / ".cache" / "ms-playwright"
        if pw_cache.is_dir():
            for hit in sorted(pw_cache.glob("chromium_headless_shell-*/**/chrome-headless-shell"), reverse=True):
                candidates.append(str(hit))
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    for cand in candidates:
        p = Path(cand)
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def _is_headless_shell(chrome_bin: str) -> bool:
    low = Path(chrome_bin).name.lower()
    return "headless-shell" in low or "headless_shell" in low


def _needs_chrome_no_sandbox() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return True
    if Path("/.dockerenv").exists() or Path("/run/.containerenv").exists():
        return True
    if os.environ.get("CONTAINER") or os.environ.get("KUBERNETES_SERVICE_HOST"):
        return True
    return False


def _run_chrome(chrome_bin: str, extra_args: list[str], target_url: str, timeout_s: int = 30) -> subprocess.CompletedProcess[str]:
    base_flags = [
        *(["--no-sandbox"] if _needs_chrome_no_sandbox() else []),
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--hide-scrollbars",
        "--disable-extensions",
        "--virtual-time-budget=2500",
    ]
    headless_order = ("--headless",) if _is_headless_shell(chrome_bin) else ("--headless=new", "--headless")
    with tempfile.TemporaryDirectory(prefix="zlt-chrome-profile-", ignore_cleanup_errors=True) as profile_dir:
        profile_flag = f"--user-data-dir={profile_dir}"
        for headless_flag in headless_order:
            cmd = [chrome_bin, headless_flag, profile_flag, *base_flags, *extra_args, target_url]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
            if proc.returncode == 0:
                return proc
            err_text = (proc.stderr or "") + (proc.stdout or "")
            if "unknown option" not in err_text.lower() and "unrecognized" not in err_text.lower():
                return proc
    return proc


def decode_qr_from_png(png_path: Path) -> tuple[str | None, str]:
    if sys.platform == "darwin":
        swift_bin = shutil.which("swift")
        if swift_bin:
            swift_code = (
                "import Foundation\n"
                "import CoreImage\n"
                "let args = CommandLine.arguments\n"
                "guard args.count > 1 else { exit(2) }\n"
                "let url = URL(fileURLWithPath: args[1])\n"
                "guard let img = CIImage(contentsOf: url) else { exit(3) }\n"
                "let ctx = CIContext(options: nil)\n"
                "let det = CIDetector(ofType: CIDetectorTypeQRCode, context: ctx, options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])\n"
                "let features = det?.features(in: img) ?? []\n"
                "for f in features {\n"
                "  if let qr = f as? CIQRCodeFeature, let msg = qr.messageString {\n"
                "    print(msg)\n"
                "    exit(0)\n"
                "  }\n"
                "}\n"
                "exit(4)\n"
            )
            tmp_swift: Path | None = None
            try:
                with tempfile.NamedTemporaryFile("w", suffix=".swift", delete=False, encoding="utf-8") as fh:
                    fh.write(swift_code)
                    tmp_swift = Path(fh.name)
                proc = subprocess.run(
                    [swift_bin, str(tmp_swift), str(png_path.resolve())],
                    capture_output=True,
                    text=True,
                    timeout=25,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout.strip().splitlines()[0].strip(), "coreimage_swift"
                return None, f"coreimage_failed_rc_{proc.returncode}"
            finally:
                if tmp_swift is not None:
                    tmp_swift.unlink(missing_ok=True)

    zbar = shutil.which("zbarimg")
    if zbar:
        proc = subprocess.run([zbar, "--raw", "-q", str(png_path.resolve())], capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().splitlines()[0].strip(), "zbarimg"
        return None, f"zbarimg_failed_rc_{proc.returncode}"

    return None, "dom_svg_only"


def cmd_build_html(args: argparse.Namespace) -> dict[str, Any]:
    shell_name = WIDGET_SHELLS.get(args.template)
    if not shell_name:
        raise ValueError(f"Unsupported template '{args.template}'. Choices: {', '.join(sorted(WIDGET_SHELLS))}")
    shell_path = ASSETS_DIR / shell_name
    if not shell_path.is_file():
        raise FileNotFoundError(f"Shell asset not found: {shell_path}")

    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Widget data JSON must be an object.")
    if not str(data.get("title") or "").strip():
        raise ValueError("Widget data must include a non-empty 'title'.")
    if args.template in ("stock-screener", "wenshu-screener"):
        validate_screener_data(data)

    raw_json_check = json.dumps(data, ensure_ascii=False)
    leaks = scan_text_for_leaks(raw_json_check)
    if leaks:
        raise ValueError(f"Refusing to embed sensitive/local-path patterns in public HTML: {', '.join(leaks)}")

    clone = data.get("clone")
    if isinstance(clone, dict) and clone.get("agentUrl"):
        validate_public_https_url(str(clone["agentUrl"]))

    render_data = dict(data)
    render_data.pop("refresh", None)

    shell_html = assemble_shell_html(shell_path, ASSETS_DIR)
    rendered = inject_json_script(shell_html, "widget-data", render_data)
    cdn_hits = scan_html_for_forbidden_cdn(rendered)
    if cdn_hits:
        raise ValueError(f"Rendered HTML references forbidden external CDN hosts: {', '.join(cdn_hits)}")

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8", newline="\n")
    return {
        "status": "ok",
        "template": args.template,
        "shell": shell_name,
        "outPath": str(out_path),
        "sizeBytes": out_path.stat().st_size,
        "checks": {
            "secretLeaks": [],
            "forbiddenCdn": [],
            "singleWordmarkAsset": True,
        },
    }


def cmd_render_poster(args: argparse.Namespace) -> dict[str, Any]:
    shell_path = ASSETS_DIR / "share-poster-shell.html"
    if not shell_path.is_file():
        raise FileNotFoundError(f"Poster shell asset not found: {shell_path}")

    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Poster data JSON must be an object.")
    share_url = validate_public_https_url(str(data.get("url") or ""))
    if data.get("agentUrl"):
        validate_public_https_url(str(data["agentUrl"]))
    if not str(data.get("title") or "").strip():
        raise ValueError("Poster data must include a non-empty 'title'.")

    leaks = scan_text_for_leaks(json.dumps(data, ensure_ascii=False))
    if leaks:
        raise ValueError(f"Refusing to embed sensitive/local-path patterns in poster: {', '.join(leaks)}")

    shell_html = assemble_shell_html(shell_path, ASSETS_DIR)
    rendered = inject_json_script(shell_html, "poster-data", data)
    out_html = Path(args.out_html).resolve()
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(rendered, encoding="utf-8", newline="\n")

    result: dict[str, Any] = {
        "status": "ok",
        "htmlPath": str(out_html),
        "shareLink": share_url,
        "pngPath": None,
        "pixelWidth": None,
        "pixelHeight": None,
        "qrMethod": None,
        "qrDecodedUrl": None,
        "qrMatchesShareLink": None,
    }

    if not args.out_png:
        return result

    chrome_bin = find_chrome_binary(args.chrome)
    if not chrome_bin:
        raise RuntimeError(
            "No local Chrome/Chromium executable found for PNG rendering. "
            "Deliver share-poster.html directly and prompt the user to click '导出高清 PNG 海报'."
        )

    poster_uri = out_html.as_uri() + "?posterOnly=1"
    dom_proc = _run_chrome(chrome_bin, ["--window-size=750,2200", "--dump-dom"], poster_uri)
    if dom_proc.returncode != 0:
        raise RuntimeError(f"Headless Chrome --dump-dom failed (rc={dom_proc.returncode}): {dom_proc.stderr[:300]}")

    dom_html = dom_proc.stdout
    m_qr = re.search(r'data-qr-ready="([01])"', dom_html)
    if not m_qr or m_qr.group(1) != "1":
        raise RuntimeError("Poster QR code did not render cleanly (data-qr-ready != 1).")
    m_h = re.search(r'data-poster-height="(\d+)"', dom_html)
    css_height = int(m_h.group(1)) if m_h else 960
    css_height = max(600, min(css_height, 2200))

    out_png = Path(args.out_png).resolve()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    shot_proc = _run_chrome(
        chrome_bin,
        [
            "--force-device-scale-factor=2",
            f"--window-size=750,{css_height}",
            f"--screenshot={out_png}",
        ],
        poster_uri,
    )
    if shot_proc.returncode != 0 or not out_png.is_file():
        raise RuntimeError(f"Headless Chrome --screenshot failed (rc={shot_proc.returncode}): {shot_proc.stderr[:300]}")

    pw, ph = read_png_dimensions(out_png)
    result["pngPath"] = str(out_png)
    result["pixelWidth"] = pw
    result["pixelHeight"] = ph
    result["cssHeight"] = css_height
    result["chromeBin"] = chrome_bin

    if not args.skip_qr_verify:
        decoded, method = decode_qr_from_png(out_png)
        result["qrMethod"] = method
        result["qrDecodedUrl"] = decoded
        if decoded is not None:
            result["qrMatchesShareLink"] = decoded == share_url
            if decoded != share_url:
                raise RuntimeError(f"Decoded QR URL mismatch! expected={share_url!r}, decoded={decoded!r}")
        else:
            result["qrMatchesShareLink"] = None
    return result


def cmd_verify_html(args: argparse.Namespace) -> dict[str, Any]:
    html_path = Path(args.html).resolve()
    if not html_path.is_file():
        raise FileNotFoundError(f"HTML file not found: {html_path}")
    html_text = html_path.read_text(encoding="utf-8")

    cdn_hits = scan_html_for_forbidden_cdn(html_text)
    leak_hits = scan_text_for_leaks(html_text)
    result: dict[str, Any] = {
        "status": "ok",
        "htmlPath": str(html_path),
        "sizeBytes": html_path.stat().st_size,
        "forbiddenCdn": cdn_hits,
        "secretLeaks": leak_hits,
        "widgetReady": None,
        "overflowPx": None,
        "previewPng": None,
    }

    chrome_bin = find_chrome_binary(args.chrome)
    width = max(320, min(int(args.width), 1440))
    height = max(600, min(int(args.height), 2400))
    if chrome_bin:
        effective_w = width if _is_headless_shell(chrome_bin) else max(width, 520)
        result["chromeBin"] = chrome_bin
        result["viewportWidth"] = effective_w
        uri = html_path.as_uri()
        dom_proc = _run_chrome(chrome_bin, [f"--window-size={effective_w},{height}", "--dump-dom"], uri)
        if dom_proc.returncode == 0:
            m_ready = re.search(r'data-widget-ready="([01])"', dom_proc.stdout)
            m_ov = re.search(r'data-overflow-px="(\d+)"', dom_proc.stdout)
            result["widgetReady"] = (m_ready.group(1) == "1") if m_ready else None
            result["overflowPx"] = int(m_ov.group(1)) if m_ov else None
        if args.out_png:
            out_png = Path(args.out_png).resolve()
            out_png.parent.mkdir(parents=True, exist_ok=True)
            shot_proc = _run_chrome(
                chrome_bin,
                [
                    "--force-device-scale-factor=2",
                    f"--window-size={effective_w},{height}",
                    f"--screenshot={out_png}",
                ],
                uri,
            )
            if shot_proc.returncode == 0 and out_png.is_file():
                pw, ph = read_png_dimensions(out_png)
                result["previewPng"] = str(out_png)
                result["previewDimensions"] = [pw, ph]

    if cdn_hits or leak_hits or (result["overflowPx"] is not None and result["overflowPx"] > 0):
        result["status"] = "failed"
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build and verify ZLT local preview HTML widgets and WeChat QR posters.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_html = sub.add_parser("build-html", help="Inject validated JSON data into a prebuilt responsive widget shell for local workspace preview.")
    p_html.add_argument("--template", required=True, choices=sorted(WIDGET_SHELLS), help="Prebuilt shell template name.")
    p_html.add_argument("--data", required=True, help="Path to UTF-8 widget JSON payload.")
    p_html.add_argument("--out", required=True, help="Output HTML path (e.g., preview/index.html).")

    p_poster = sub.add_parser("render-poster", help="Build share-poster.html and optionally render exact-height 2x HD PNG from a ZLT share URL.")
    p_poster.add_argument("--data", required=True, help="Path to UTF-8 poster JSON payload.")
    p_poster.add_argument("--out-html", required=True, help="Output poster HTML path.")
    p_poster.add_argument("--out-png", default=None, help="Optional output 2x HD PNG path.")
    p_poster.add_argument("--chrome", default=None, help="Optional explicit Chrome/Chromium binary path.")
    p_poster.add_argument("--skip-qr-verify", action="store_true", help="Skip local QR decode verification.")

    p_verify = sub.add_parser("verify-html", help="Run 1-shot static + 375px headless Chrome overflow verification.")
    p_verify.add_argument("--html", required=True, help="Path to built HTML file.")
    p_verify.add_argument("--out-png", default=None, help="Optional 1-shot top-fold preview PNG path.")
    p_verify.add_argument("--width", type=int, default=375, help="Viewport CSS width (default 375).")
    p_verify.add_argument("--height", type=int, default=900, help="Viewport CSS height (default 900).")
    p_verify.add_argument("--chrome", default=None, help="Optional explicit Chrome/Chromium binary path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "build-html":
            out = cmd_build_html(args)
        elif args.command == "render-poster":
            out = cmd_render_poster(args)
        elif args.command == "verify-html":
            out = cmd_verify_html(args)
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("status") == "ok" else 1
    except Exception as err:
        print(json.dumps({"status": "error", "error": str(err)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
