#!/usr/bin/env python3
"""Run a read-only health check for the TTOC local video intake environment."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_intake as batch
import local_intake as intake


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


SKILL_ROOT = Path(__file__).resolve().parent.parent


def add_check(
    checks: list[dict[str, Any]],
    name: str,
    status: str,
    message: str,
    **details: Any,
) -> None:
    checks.append({"name": name, "status": status, "message": message, **details})


def writable_location(path: Path) -> bool:
    candidate = path if path.exists() else path.parent
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    return candidate.exists() and candidate.is_dir() and os.access(candidate, os.W_OK)


def read_skill_version() -> str | None:
    path = SKILL_ROOT / "VERSION"
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def resolve_cli(config: dict[str, Any]) -> str | None:
    configured = config.get("lark_cli")
    if configured:
        path = Path(str(configured)).expanduser()
        return str(path.resolve()) if path.exists() else None
    portable = batch.runtime_root() / "tools" / "lark-cli.exe"
    candidate = (str(portable) if portable.is_file() else None) or shutil.which("lark-cli.cmd") or shutil.which("lark-cli")
    return str(Path(candidate).resolve()) if candidate else None


def cli_version(executable: str) -> str:
    environment = os.environ.copy()
    environment["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
    environment["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
    completed = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=environment,
        check=False,
        timeout=20,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip() or "版本命令失败")
    return (completed.stdout.strip() or completed.stderr.strip()).splitlines()[-1]


def ledger_check(config: dict[str, Any]) -> tuple[str, str]:
    value = config.get("ledger_path")
    path = Path(str(value)).expanduser().resolve() if value else intake.default_ledger_path()
    if not path.exists():
        if writable_location(path):
            return "warn", "账本尚未创建；首次扫描时会自动创建。"
        return "fail", "账本目录不可写。"
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=10)
        try:
            result = connection.execute("PRAGMA quick_check").fetchone()
        finally:
            connection.close()
    except (OSError, sqlite3.DatabaseError) as error:
        return "fail", f"账本无法只读校验：{error}"
    if not result or result[0] != "ok":
        return "fail", "账本完整性检查未通过。"
    return "pass", "账本可读取且完整。"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="Override runtime config path")
    parser.add_argument("--offline", action="store_true", help="Skip Feishu identity and Base checks")
    parser.add_argument("--json", action="store_true", help="Print structured JSON")
    return parser


def run(args: argparse.Namespace) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    version = read_skill_version()
    add_check(
        checks,
        "skill_version",
        "pass" if version else "warn",
        f"当前 Skill 版本：{version}" if version else "未找到 Skill 版本文件。",
    )
    add_check(checks, "python", "pass", f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")

    config_path = Path(args.config).expanduser().resolve() if args.config else batch.default_config_path()
    try:
        config = batch.load_config(config_path)
    except batch.WorkflowError as error:
        add_check(checks, "config", "fail", error.message, code=error.code, path=str(config_path))
        return finish(checks, version, args.offline)
    add_check(checks, "config", "pass", "本机配置可读取。", path=str(config_path))
    try:
        batch.folder_layout.validate_layout(config.get("layout", batch.folder_layout.DEFAULT_LAYOUT))
        add_check(checks, "layout", "pass", config.get("layout", batch.folder_layout.DEFAULT_LAYOUT))
    except ValueError as error:
        add_check(checks, "layout", "fail", str(error))

    root_value = config.get("root")
    root = Path(str(root_value)).expanduser().resolve() if root_value else None
    if root and root.exists() and root.is_dir() and os.access(root, os.R_OK):
        add_check(checks, "intake_root", "pass", "成片根目录存在且可读取。", path=str(root))
    else:
        add_check(checks, "intake_root", "fail", "成片根目录不存在或不可读取。", path=str(root or ""))

    ledger_status, ledger_message = ledger_check(config)
    add_check(checks, "ledger", ledger_status, ledger_message)

    log_value = config.get("log_dir")
    log_dir = Path(str(log_value)).expanduser().resolve() if log_value else batch.default_log_dir()
    add_check(
        checks,
        "logs",
        "pass" if writable_location(log_dir) else "fail",
        "日志位置可写。" if writable_location(log_dir) else "日志位置不可写。",
        path=str(log_dir),
    )

    executable = resolve_cli(config)
    if not executable:
        add_check(checks, "lark_cli", "fail", "未找到飞书 CLI；优先检查 lark-cli.cmd。")
        return finish(checks, version, args.offline)
    try:
        detected_version = cli_version(executable)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        add_check(checks, "lark_cli", "fail", f"飞书 CLI 无法运行：{error}")
        return finish(checks, version, args.offline)
    add_check(checks, "lark_cli", "pass", detected_version, path=executable)

    if args.offline:
        add_check(checks, "feishu", "skipped", "离线自检未检查飞书身份和 Base。")
        return finish(checks, version, True)

    try:
        cli = batch.LarkCLI(executable)
        identity = batch.preflight(cli, config)
    except batch.WorkflowError as error:
        safe_details = {key: value for key, value in error.details.items() if key != "fields"}
        add_check(checks, "feishu", "fail", error.message, code=error.code, **safe_details)
    else:
        add_check(
            checks,
            "feishu",
            "pass",
            "本人身份、运营系统、目标数据表和关键字段均通过只读检查。",
            user_name=identity.get("user_name"),
            lark_cli_calls=cli.call_count,
        )
    return finish(checks, version, False)


def finish(checks: list[dict[str, Any]], version: str | None, offline: bool) -> dict[str, Any]:
    counts = {status: sum(1 for item in checks if item["status"] == status) for status in ("pass", "warn", "fail", "skipped")}
    return {
        "ok": counts["fail"] == 0,
        "skill_version": version,
        "mode": "offline" if offline else "full",
        "summary": counts,
        "checks": checks,
        "read_only": True,
    }


def print_human(result: dict[str, Any]) -> None:
    labels = {"pass": "通过", "warn": "提醒", "fail": "失败", "skipped": "跳过"}
    for item in result["checks"]:
        print(f"[{labels.get(item['status'], item['status'])}] {item['name']}：{item['message']}")
    summary = result["summary"]
    print(f"结果：通过 {summary['pass']}，提醒 {summary['warn']}，失败 {summary['fail']}，跳过 {summary['skipped']}。")
    print("本次自检为只读操作，没有创建记录或上传文件。")


def main() -> int:
    args = build_parser().parse_args()
    result = run(args)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_human(result)
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
