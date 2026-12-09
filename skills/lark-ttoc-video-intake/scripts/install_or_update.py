#!/usr/bin/env python3
"""Install or update the TTOC Skill while preserving private runtime data."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


SKILL_NAME = "lark-ttoc-video-intake"
RELEASE_ENTRIES = ("SKILL.md", "VERSION", "agents", "scripts", "references")
REQUIRED_FILES = (
    "SKILL.md",
    "VERSION",
    "agents/openai.yaml",
    "scripts/batch_intake.py",
    "scripts/local_intake.py",
    "scripts/self_check.py",
    "scripts/install_or_update.py",
    "scripts/folder_layout.py",
    "scripts/auth_minimal.py",
    "scripts/run.ps1",
    "scripts/run.cmd",
    "scripts/run_task.py",
    "scripts/prepare_runtime.ps1",
    "scripts/review_rules.py",
)
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")
PLATFORMS = ("codex", "antigravity", "antigravity-cli", "claude-code", "workbuddy", "deepseek", "harness", "custom")
EXPLICIT_DESTINATION_PLATFORMS = ("workbuddy", "deepseek", "harness", "custom")


class InstallError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, **self.details}


def default_destination(platform: str) -> Path:
    if platform in EXPLICIT_DESTINATION_PLATFORMS:
        raise InstallError("destination_required", "请先确认该 Agent 的本地技能目录并提供 --destination；不猜路径。WorkBuddy 也可使用上传技能入口。")
    if platform == "codex":
        modern = Path.home() / ".agents" / "skills" / SKILL_NAME
        legacy = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "skills" / SKILL_NAME
        # Update an existing legacy installation instead of creating a stale duplicate.
        return legacy if legacy.exists() and not modern.exists() else modern
    roots = {
        "antigravity": Path.home() / ".gemini" / "config" / "skills",
        "antigravity-cli": Path.home() / ".gemini" / "antigravity-cli" / "skills",
        "claude-code": Path.home() / ".claude" / "skills",
    }
    return roots[platform] / SKILL_NAME


def _is_reparse_or_symlink(path: Path) -> bool:
    import stat

    for current in (path, *path.parents):
        if current.exists() and (
            current.is_symlink()
            or getattr(current.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        ):
            return True
    return False


def discover_installed_targets(workspaces: Iterable[str] | None = None) -> list[tuple[str, Path]]:
    candidates: list[tuple[str, Path]] = [
        ("codex", Path.home() / ".agents" / "skills" / SKILL_NAME),
        ("codex", Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "skills" / SKILL_NAME),
        ("antigravity", Path.home() / ".gemini" / "config" / "skills" / SKILL_NAME),
        ("antigravity-cli", Path.home() / ".gemini" / "antigravity-cli" / "skills" / SKILL_NAME),
        ("claude-code", Path.home() / ".claude" / "skills" / SKILL_NAME),
    ]
    for workspace in workspaces or ():
        ws_root = Path(workspace).expanduser()
        if not ws_root.is_dir():
            continue
        candidates.append(("antigravity", ws_root / ".agents" / "skills" / SKILL_NAME))
        candidates.append(("claude-code", ws_root / ".claude" / "skills" / SKILL_NAME))
    found: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for platform, raw_path in candidates:
        absolute = raw_path.expanduser().absolute()
        if not (absolute / "SKILL.md").is_file():
            continue
        if _is_reparse_or_symlink(absolute):
            continue
        resolved = absolute.resolve()
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            found.append((platform, resolved))
    return found


def sync_all_installed(args: argparse.Namespace) -> dict[str, Any]:
    if args.destination:
        raise InstallError("conflicting_options", "--all-installed 不能与 --destination 同时使用。")
    source = resolve_source(args.source)
    source_info = validate_skill(source)
    targets = discover_installed_targets(args.workspace)
    if not targets:
        raise InstallError(
            "no_installed_targets",
            "未在已知位置发现已安装的 lark-ttoc-video-intake；请指定 --platform 或 --destination。",
        )
    results: list[dict[str, Any]] = []
    for platform, destination in targets:
        child_args = argparse.Namespace(
            source=str(source),
            platform=platform,
            destination=str(destination),
            dry_run=args.dry_run,
            json=args.json,
            all_installed=False,
            workspace=[],
        )
        results.append(install(child_args))
    return {
        "ok": True,
        "status": "would_sync" if args.dry_run else "synced",
        "version": source_info["version"],
        "source": str(source),
        "target_count": len(results),
        "targets": results,
        "private_data_preserved": True,
        **({"dry_run": True} if args.dry_run else {}),
    }


def runtime_config_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    parent = Path(local) if local else Path.home() / ".local" / "share"
    return parent / "Codex" / SKILL_NAME / "config.json"


def resolve_source(value: str | None) -> Path:
    source = Path(value).expanduser().resolve() if value else Path(__file__).resolve().parent.parent
    if not (source / "SKILL.md").is_file() and (source / SKILL_NAME / "SKILL.md").is_file():
        source = source / SKILL_NAME
    return source.resolve()


def release_files(root: Path) -> Iterable[Path]:
    for entry_name in RELEASE_ENTRIES:
        entry = root / entry_name
        if entry.is_file():
            yield entry
        elif entry.is_dir():
            for path in sorted(entry.rglob("*"), key=lambda item: item.as_posix().casefold()):
                if path.is_file() and "__pycache__" not in path.parts and path.suffix.casefold() != ".pyc":
                    yield path


def release_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in release_files(root):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def validate_skill(root: Path, complete: bool = True) -> dict[str, str]:
    # Older releases cannot contain newly introduced helpers. Still read their
    # version/digest so updates retain downgrade and same-version protections.
    required = REQUIRED_FILES if complete else ("SKILL.md", "VERSION")
    missing = [relative for relative in required if not (root / relative).is_file()]
    if missing:
        raise InstallError("invalid_release", "发布包缺少必要文件。", {"missing": missing})
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    if not VERSION_PATTERN.fullmatch(version):
        raise InstallError("invalid_version", "VERSION 必须使用 x.y.z 格式。", {"value": version})
    skill_text = (root / "SKILL.md").read_text(encoding="utf-8")
    if not re.search(rf"(?m)^name:\s*{re.escape(SKILL_NAME)}\s*$", skill_text):
        raise InstallError("invalid_skill_name", "SKILL.md 名称与安装目录不一致。")
    for path in (root / "scripts").glob("*.py"):
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except (OSError, SyntaxError, UnicodeError) as error:
            raise InstallError(
                "invalid_python",
                "发布包中的 Python 脚本无法通过语法检查。",
                {"file": path.name, "detail": str(error)},
            ) from error
    return {"version": version, "digest": release_digest(root)}


def version_tuple(value: str) -> tuple[int, int, int]:
    return tuple(int(part) for part in value.split("."))  # type: ignore[return-value]


def copy_release(source: Path, stage: Path) -> None:
    stage.mkdir(parents=False, exist_ok=False)
    for entry_name in RELEASE_ENTRIES:
        source_entry = source / entry_name
        destination_entry = stage / entry_name
        if source_entry.is_dir():
            shutil.copytree(
                source_entry,
                destination_entry,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        elif source_entry.is_file():
            shutil.copy2(source_entry, destination_entry)


def offline_self_check(destination: Path) -> dict[str, Any]:
    config_path = runtime_config_path()
    if not config_path.exists():
        return {
            "status": "setup_required",
            "message": "Skill 已安装；请通过安装包 setup.ps1 或智能体选择本人根目录和目录模板。",
        }
    completed = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(destination / "scripts" / "self_check.py"),
            "--offline",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=60,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {"status": "warning", "message": "更新完成，但本地自检没有返回有效 JSON。"}
    return {
        "status": "passed" if completed.returncode == 0 and payload.get("ok") is True else "warning",
        "message": "本地只读自检通过。" if completed.returncode == 0 and payload.get("ok") is True else "更新完成，但本地环境仍有需要处理的项目。",
        "summary": payload.get("summary"),
    }


def install(args: argparse.Namespace) -> dict[str, Any]:
    source = resolve_source(args.source)
    raw_destination = Path(args.destination).expanduser().absolute() if args.destination else default_destination(args.platform).absolute()
    import stat
    for current in (raw_destination, *raw_destination.parents):
        if current.exists() and (current.is_symlink() or getattr(current.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise InstallError("unsafe_destination", "安装位置不能经过链接或目录联接。")
    destination = (
        Path(args.destination).expanduser().resolve()
        if args.destination
        else default_destination(args.platform).resolve()
    )
    source_info = validate_skill(source)
    if destination.name != SKILL_NAME:
        raise InstallError("unsafe_destination", "目标必须是独立的 lark-ttoc-video-intake 技能目录。")
    private_root = runtime_config_path().parent.resolve()
    if destination == private_root or private_root in destination.parents or destination in private_root.parents:
        raise InstallError("unsafe_destination", "不得把运行数据目录作为 Skill 安装位置。")
    if source != destination and (source in destination.parents or destination in source.parents):
        raise InstallError("unsafe_destination", "源目录和目标目录不能互相包含。")
    import stat
    for current in (destination, *destination.parents):
        if current.exists() and (current.is_symlink() or getattr(current.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise InstallError("unsafe_destination", "安装位置不能经过链接或目录联接。")
    for current in source.rglob("*"):
        if current.is_symlink() or getattr(current.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise InstallError("unsafe_source", "发布包不能包含链接或目录联接。")

    if source == destination:
        return {
            "ok": True,
            "status": "already_installed_source",
            "version": source_info["version"],
            "source": str(source),
            "destination": str(destination),
            "platform": args.platform,
            "self_check": offline_self_check(destination),
            "private_data_preserved": True,
        }

    installed_info: dict[str, str] | None = None
    if destination.exists():
        try:
            installed_info = validate_skill(destination, complete=False)
        except (InstallError, OSError, UnicodeError):
            installed_info = None
        if installed_info and version_tuple(source_info["version"]) < version_tuple(installed_info["version"]):
            raise InstallError(
                "downgrade_forbidden",
                "发布包版本低于本机版本，未执行降级。",
                {"source_version": source_info["version"], "installed_version": installed_info["version"]},
            )
        if installed_info and source_info["digest"] == installed_info["digest"]:
            return {
                "ok": True,
                "status": "already_current",
                "version": source_info["version"],
                "source": str(source),
                "destination": str(destination),
                "platform": args.platform,
                "self_check": offline_self_check(destination),
                "private_data_preserved": True,
            }
        if installed_info and source_info["version"] == installed_info["version"]:
            raise InstallError(
                "version_not_bumped",
                "发布包内容已变化，但版本号没有增加。",
                {"version": source_info["version"]},
            )

    result = {
        "ok": True,
        "status": "would_update" if destination.exists() else "would_install",
        "source_version": source_info["version"],
        "installed_version": installed_info.get("version") if installed_info else None,
        "source": str(source),
        "destination": str(destination),
        "platform": args.platform,
        "private_data_preserved": True,
    }
    if args.dry_run:
        result["dry_run"] = True
        return result

    destination.parent.mkdir(parents=True, exist_ok=True)
    nonce = uuid.uuid4().hex[:8]
    stage = destination.parent / f".{SKILL_NAME}.stage-{nonce}"
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    old_label = installed_info.get("version") if installed_info else "unknown"
    backup_root = destination.parent.parent / "skill-backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = backup_root / f"{SKILL_NAME}-{old_label}-{timestamp}-{nonce}"
    failed = backup_root / f"{SKILL_NAME}-failed-{timestamp}-{nonce}"
    moved_old = False
    moved_new = False
    try:
        copy_release(source, stage)
        staged_info = validate_skill(stage)
        if staged_info != source_info:
            raise InstallError("stage_mismatch", "暂存副本与发布包校验不一致。")
        if destination.exists():
            destination.rename(backup)
            moved_old = True
        stage.rename(destination)
        moved_new = True
        validate_skill(destination)
    except Exception as error:
        if moved_new and destination.exists():
            destination.rename(failed)
        elif stage.exists():
            stage.rename(failed)
        if moved_old and backup.exists() and not destination.exists():
            backup.rename(destination)
        if isinstance(error, InstallError):
            raise
        raise InstallError("install_failed", "安装或更新失败，旧版本已恢复。", {"detail": str(error)}) from error

    result.update(
        {
            "status": "updated" if moved_old else "installed",
            "version": source_info["version"],
            "backup": str(backup) if moved_old else None,
            "self_check": offline_self_check(destination),
        }
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", help="Release folder or a parent containing the Skill folder")
    parser.add_argument("--platform", choices=PLATFORMS, default="codex", help="Target agent platform")
    parser.add_argument("--destination", help="Override the selected platform Skill destination")
    parser.add_argument(
        "--all-installed",
        action="store_true",
        help="Update every existing installed copy across known Agent skill directories and --workspace roots",
    )
    parser.add_argument(
        "--workspace",
        action="append",
        default=[],
        help="Additional project workspace root to inspect when using --all-installed (repeatable)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and show the plan without copying")
    parser.add_argument("--json", action="store_true", help="Print structured JSON")
    return parser


def print_human(result: dict[str, Any]) -> None:
    if result.get("status") in ("synced", "would_sync"):
        heading = "检查通过，可同步更新所有已安装平台" if result.get("dry_run") else "已完成多平台同步更新"
        print(f"{heading}：v{result.get('version')}（共 {result.get('target_count', 0)} 处）")
        for item in result.get("targets", []):
            print(f"- [{item.get('platform')}] {item.get('destination')} -> {item.get('status')}")
            if item.get("backup"):
                print(f"  旧版本备份：{item['backup']}")
        print("个人路径、客户映射、防重账本、日志和飞书凭证均未复制或覆盖。")
        print("请新建对应平台会话加载新版本。")
        return
    messages = {
        "installed": "安装完成",
        "updated": "更新完成",
        "already_current": "当前已经是最新版本",
        "already_installed_source": "当前目录就是已安装的 Skill",
        "would_install": "检查通过，可以安装",
        "would_update": "检查通过，可以更新",
    }
    print(f"{messages.get(result.get('status'), result.get('status'))}：v{result.get('version') or result.get('source_version')}")
    print(f"目标平台：{result.get('platform')}")
    print(f"安装位置：{result.get('destination')}")
    if result.get("backup"):
        print(f"旧版本备份：{result['backup']}")
    self_check = result.get("self_check")
    if isinstance(self_check, dict):
        print(f"本地自检：{self_check.get('message')}")
    print("个人路径、客户映射、防重账本、日志和飞书凭证均未复制或覆盖。")
    print("此命令仅安装/更新技能；本地自检不代表已完成飞书授权。首次部署须继续最小授权和联网自检。")
    print("请新建当前平台会话加载新版本；日常上传直接向智能体提出自然语言请求。")


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = sync_all_installed(args) if args.all_installed else install(args)
    except (InstallError, OSError, UnicodeError) as error:
        payload = error.as_dict() if isinstance(error, InstallError) else {"code": "filesystem_error", "message": str(error)}
        result = {"ok": False, "error": payload}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result.get("ok"):
        print_human(result)
    else:
        print(f"安装或更新未完成：{result['error']['message']}")
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
