"""无第三方依赖的项目基础检查；不能证明算法、交易或部署正确。"""
import argparse
import ast
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys


def _configure_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.external = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "iframe", "img") and "src" in attrs:
            self.external.append(tag + " src")
        if tag == "link":
            self.external.append("link")


def inspect(root):
    failures, warnings = [], []
    required = ("main.py", "settings.json", "settings.html", "README.md", "strategy-project.json")
    for name in required:
        if not (root / name).is_file():
            failures.append("缺少文件：" + name)
    if failures:
        return failures, warnings
    try:
        code = (root / "main.py").read_text("utf-8-sig")
        tree = ast.parse(code)
        funcs = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if "initialize" not in funcs:
            failures.append("缺少initialize入口")
        if "run_main" not in code:
            failures.append("缺少run_main入口")
        imported_sleep_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "time":
                for alias in node.names:
                    if alias.name == "sleep":
                        imported_sleep_names.add(alias.asname or alias.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                failures.append("main.py含测试断言，请改为外部行为检查")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "time" and node.func.attr == "sleep":
                    failures.append("策略不得使用time.sleep实现周期检查")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in imported_sleep_names:
                failures.append("策略不得使用time.sleep实现周期检查")
        if re.search(r"spec_from_file_location|module_from_spec", code):
            failures.append("main.py不应动态包装另一份业务运行器")
        cfg = json.loads((root / "settings.json").read_text("utf-8-sig"))
        project = json.loads((root / "strategy-project.json").read_text("utf-8-sig"))
        if not isinstance(cfg, dict) or not isinstance(project, dict):
            failures.append("配置和元数据必须为JSON对象")
        else:
            if "config_version" in project and project["config_version"] != cfg.get("version"):
                failures.append("配置版本与元数据不一致")
            if project.get("status") == "reference-not-adapted":
                warnings.append("参考工程尚未适配，不可据此宣称完成")
        html = (root / "settings.html").read_text("utf-8-sig")
        page = Page()
        page.feed(html)
        if page.external or re.search(r"@import\b|url\s*\(", html, re.I):
            failures.append("设置页含外部资源依赖")
        if len(html.encode("utf-8")) > 256 * 1024 or (root / "settings.json").stat().st_size > 256 * 1024:
            failures.append("页面或JSON超过256 KiB")
        for term in ("strategy-settings-ready", "strategy-settings-init", "strategy-settings-request", "strategy-settings-response"):
            if term not in html:
                failures.append("缺少宿主通信消息：" + term)
        if "showSaveFilePicker" in html or "createWritable" in html:
            failures.append("不使用浏览器文件选择器读写JSON")
        if re.search(r"<button[^>]+type=[\"']submit", html, re.I):
            warnings.append("检查沙箱按钮是否依赖原生form提交")
        for p in root.rglob("*"):
            if p.is_file() and (p.suffix.lower() in (".db", ".sqlite", ".sqlite3", ".dll", ".pyd", ".pyc", ".log", ".zip")
                                or ".git" in p.relative_to(root).parts):
                failures.append("交付项目混入运行产物：" + p.relative_to(root).as_posix())
        warnings.append("仍需人工/浏览器/真实回测检查字段一致、模式门禁、接口身份、订单和状态恢复")
    except (OSError, ValueError, SyntaxError) as exc:
        failures.append(str(exc))
    return failures, warnings


def main():
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    root = args.project.expanduser().resolve()
    failures, warnings = inspect(root)
    result = {"status": "failed" if failures else "structure-passed", "failures": failures, "warnings": warnings}
    if (root / "main.py").is_file():
        result["main_sha256"] = hashlib.sha256((root / "main.py").read_bytes()).hexdigest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
