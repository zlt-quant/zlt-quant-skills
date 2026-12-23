"""复制明确选择的参考工程，重置身份和验收状态，不启动任何交易。"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys


def _configure_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def copy_reference(root, reference, dest):
    source_dir = root / "assets" / "examples" / reference
    if source_dir.is_dir():
        shutil.copytree(str(source_dir), str(dest))
        return
    assets_dir = root / "assets"
    prefix = "zlt-trading-template--examples--%s--" % reference
    matched = sorted(
        path for path in assets_dir.iterdir()
        if path.is_file() and path.name.startswith(prefix)
    ) if assets_dir.is_dir() else []
    if not matched:
        raise FileNotFoundError("未找到参考工程 %s 的模板资产" % reference)
    dest.mkdir(parents=True)
    for src_file in matched:
        shutil.copy2(str(src_file), str(dest / src_file.name[len(prefix):]))


def main():
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True, choices=("X01", "X02", "B06"))
    parser.add_argument("--id", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--dest", required=True, type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", args.id):
        parser.error("模板编号须为字母开头的安全标识，最多64字符")
    if not args.name.strip():
        parser.error("策略名称不能为空")
    dest = args.dest.expanduser().resolve()
    if dest.exists():
        parser.error("目标已存在，不覆盖已有策略")
    root = Path(__file__).resolve().parents[1]
    try:
        copy_reference(root, args.reference, dest)
    except FileNotFoundError as exc:
        parser.error(str(exc))
    project = {
        "algorithm_id": args.id, "name": args.name, "entry_file": "main.py",
        "config_version": json.loads((dest / "settings.json").read_text(encoding="utf-8-sig"))["version"],
        "status": "reference-not-adapted", "reference_algorithm": args.reference,
        "persistence": False, "restart_resume": False,
        "verification": "未执行，业务逻辑仍为参考算法，须完成适配和独立验证",
    }
    (dest / "strategy-project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (dest / "README.md").write_text(
        f"# {args.name}\n\n"
        f"模板编号：{args.id}。参考：{args.reference}。状态：reference-not-adapted。\n\n"
        "main.py和页面仍为参考业务，创建器仅复制，未适配算法、未创建平台策略、未运行测试或交易。\n"
        "请在适配时补全：业务规则、字段与单位、触发边界、管理范围、委托规则、调度、状态/恢复、"
        "测试场景、实际运行模式及验证结果。同步修改Python/JSON/HTML，参数保存下次正常启动生效。\n"
        "仿真和实盘使用账户实际持仓，不自动执行模拟初仓买入。不要继承参考项目的测试状态。\n",
        encoding="utf-8",
    )
    print(f"已创建参考工程：{dest}；下一步适配业务并独立验证")


if __name__ == "__main__":
    main()
