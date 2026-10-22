#!/usr/bin/env python3
"""Guide a new colleague through choosing a private local intake root."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import folder_layout


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def runtime_config_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    parent = Path(local) if local else Path.home() / ".local" / "share"
    return parent / "Codex" / "lark-ttoc-video-intake" / "config.json"


def ask_root() -> str:
    print("请准备这台电脑自己的成片根目录。")
    print(r"推荐示例：D:\TTOC成片 或 E:\TTOC成片")
    print("请选择空间充足、长期固定且本人可读写的数据盘；不要照抄其他同事的盘符。")
    return input("请输入本机成片根目录的绝对路径：").strip().strip('"')


def resolve_root(value: str) -> Path:
    if not value:
        raise ValueError("未提供成片根目录。")
    root = Path(value).expanduser()
    if not root.is_absolute():
        raise ValueError("成片根目录必须是绝对路径，例如 D:\\TTOC成片。")
    return root.resolve()


def ensure_root(root: Path, create_root: bool, interactive: bool, dry_run: bool) -> None:
    if root.exists():
        if not root.is_dir():
            raise ValueError(f"目标不是文件夹：{root}")
        return
    should_create = create_root
    if interactive and not create_root:
        answer = input(f"目录不存在，是否创建 {root}？[Y/n]：").strip().casefold()
        should_create = answer in {"", "y", "yes", "是"}
    if not should_create:
        raise ValueError(f"目录尚未准备好：{root}")
    if not dry_run:
        root.mkdir(parents=True, exist_ok=False)


def command_name(name: str) -> str | None:
    candidates = [f"{name}.cmd", name] if os.name == "nt" else [name]
    for candidate in candidates:
        located = shutil.which(candidate)
        if located:
            return located
    return None


def auth_is_valid(executable: str | None) -> bool:
    if not executable:
        return False
    environment = os.environ.copy()
    environment["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
    environment["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
    try:
        completed = subprocess.run(
            [executable, "auth", "status", "--json", "--verify"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            check=False,
            timeout=30,
        )
        payload = json.loads(completed.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return False
    return completed.returncode == 0 and payload.get("verified") is True and payload.get("identity") == "user"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="This computer's absolute intake root")
    parser.add_argument("--config", help="Override runtime config path")
    parser.add_argument("--layout", help="Storage template; ask the colleague before choosing")
    parser.add_argument("--create-root", action="store_true", help="Create the root when missing")
    parser.add_argument("--dry-run", action="store_true", help="Validate and show the plan without writing")
    parser.add_argument("--json", action="store_true", help="Print structured JSON")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    interactive = args.root is None and sys.stdin.isatty()
    config_path = Path(args.config).expanduser().resolve() if args.config else runtime_config_path()

    if config_path.exists():
        result = {
            "ok": True,
            "already_initialized": True,
            "config_path": str(config_path),
            "message": "本机配置已存在，未覆盖。",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["message"])
        return 0

    try:
        if not args.root and not interactive:
            raise ValueError("请先询问同事的成片根目录及目录层级，再提供 --root 和 --layout。")
        root = resolve_root(args.root or ask_root())
        layout = args.layout
        if not layout and interactive:
            print("请选择自己的存片习惯，不需要移动或重命名视频：")
            for index, item in enumerate(folder_layout.PRESETS, 1):
                print(f"{index}. {item}")
            selection = input("输入编号，或输入自定义模板：").strip()
            layout = folder_layout.PRESETS[int(selection)-1] if selection.isdigit() and 1 <= int(selection) <= len(folder_layout.PRESETS) else selection
        if not layout:
            raise ValueError("首次配置必须提供 --layout；禁止替同事猜测目录结构。")
        folder_layout.validate_layout(layout)
        ensure_root(root, args.create_root, interactive, args.dry_run)
    except (OSError, ValueError) as error:
        result = {"ok": False, "error": str(error), "config_path": str(config_path)}
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else f"配置未完成：{error}")
        return 2

    batch_script = Path(__file__).with_name("batch_intake.py")
    init_command = [
        sys.executable,
        "-X",
        "utf8",
        str(batch_script),
        "--init-config",
        "--root",
        str(root),
        "--config",
        str(config_path),
        "--layout", layout,
    ]
    if not args.dry_run:
        completed = subprocess.run(init_command, text=True, capture_output=True, encoding="utf-8")
        if completed.returncode != 0:
            message = completed.stderr.strip() or completed.stdout.strip() or "初始化命令失败。"
            result = {"ok": False, "error": message, "config_path": str(config_path)}
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else f"配置未完成：{message}")
            return completed.returncode

    portable = config_path.parent / "tools" / "lark-cli.exe"
    lark_cli = str(portable) if portable.is_file() else command_name("lark-cli")
    checks = {
        "lark_cli": lark_cli is not None,
        "feishu_user_authorized": auth_is_valid(lark_cli) if not args.dry_run else None,
    }
    next_steps = []
    if not checks["lark_cli"]:
        next_steps.append("在当前智能体中说：安装并配置飞书 CLI。")
    elif checks["feishu_user_authorized"]:
        next_steps.append("飞书 user 身份已经有效，不需要重新授权。")
    else:
        next_steps.append("仅首次或授权失效时，在当前智能体中说：完成飞书 Base 最小授权。")
    next_steps.extend([
        "在当前智能体中说：检查飞书上传环境。",
        "日常直接说：检查今天的新视频，或上传今天的视频。",
    ])
    result = {
        "ok": True,
        "dry_run": args.dry_run,
        "root": str(root),
        "layout": layout,
        "config_path": str(config_path),
        "prerequisites": checks,
        "next_steps": next_steps,
        "privacy": "客户映射保存在本机运行目录，不写入或复制到共享 Skill。",
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"本机成片根目录：{root}")
        print(f"本机配置位置：{config_path}")
        print("下一步：")
        for index, item in enumerate(next_steps, start=1):
            print(f"  {index}. {item}")
        print(result["privacy"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
