#!/usr/bin/env python3
"""Preview or upload today's TTOC videos with cached customer mappings and logs."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_intake as intake
import folder_layout
import review_rules


def intake_timezone(name):
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name == "Asia/Shanghai":
            return timezone(timedelta(hours=8))
        raise


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


CONFIG_VERSION = 1
MAX_DATE_RANGE_DAYS = 31
DEFAULT_COMPLETED_AT_FIELD_ID = "fldwKWYTeV"
UNSAFE_CMD_NAME = re.compile(r"[&|<>^%!]")


class WorkflowError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, **self.details}


class LocalNoOp(RuntimeError):
    """Stop a batch successfully after a conclusive local-only check."""


def lock_owner(handle: Any) -> dict[str, Any]:
    try:
        # Byte zero is reserved for the OS lock; metadata starts at byte one so
        # another process can still report which task currently owns the lock.
        handle.seek(1)
        raw = handle.read().decode("utf-8", errors="replace").strip(" \x00\r\n")
        payload = json.loads(raw) if raw else {}
        return payload if isinstance(payload, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


@contextmanager
def single_run_lock(path: Path, args: argparse.Namespace) -> Iterator[None]:
    """Hold a process-owned, non-blocking lock without relying on stale-file deletion."""

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    locked = False
    unlock = None
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b" ")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

                def unlock() -> None:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

                def unlock() -> None:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            locked = True
        except (OSError, BlockingIOError) as error:
            owner = lock_owner(handle)
            details: dict[str, Any] = {"lock_path": str(path)}
            if owner:
                details["active_run"] = {
                    key: owner.get(key) for key in ("pid", "started_at", "mode", "date") if owner.get(key) is not None
                }
            raise WorkflowError(
                "already_running",
                "这台电脑已有 TTOC 上传任务正在运行，本次未重复启动。",
                details,
            ) from error

        lock_date = (
            f"{args.date_from}..{args.date_to}"
            if getattr(args, "date_from", None) or getattr(args, "date_to", None)
            else (args.date or "today")
        )
        metadata = {
            "pid": os.getpid(),
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": "upload" if args.commit else "preview",
            "date": lock_date,
        }
        encoded = (json.dumps(metadata, ensure_ascii=False) + "\n").encode("utf-8")
        handle.seek(1)
        handle.truncate()
        handle.write(encoded)
        handle.flush()
        yield
    finally:
        if locked and unlock is not None:
            try:
                unlock()
            except OSError:
                pass
        handle.close()


def runtime_root() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    root = Path(local) if local else Path.home() / ".local" / "share"
    return root / "Codex" / "lark-ttoc-video-intake"


def default_config_path() -> Path:
    return runtime_root() / "config.json"


def default_log_dir() -> Path:
    return runtime_root() / "logs"


def default_config() -> dict[str, Any]:
    return {
        "version": CONFIG_VERSION,
        "root": None,
        "layout": folder_layout.DEFAULT_LAYOUT,
        "timezone": "Asia/Shanghai",
        "stability_seconds": 2.0,
        "ready_marker": None,
        "ledger_path": None,
        "log_dir": None,
        "lark_cli": None,
        "auto_cache_customers": True,
        "align_folder_date": False,
        "review_policy": {"max_new_files": 30, "max_file_bytes": None, "max_batch_bytes": None},
        "name_review_groups": [],
        "base": {
            "url": "https://mxv5aczfgao.feishu.cn/base/KVpvbBlL4aOepUsoyoscwyZZnMe?table=tblLZArVLQYN1sCN&view=vewaR5wrjM",
            "base_token": "KVpvbBlL4aOepUsoyoscwyZZnMe",
            "video_table_id": "tblLZArVLQYN1sCN",
            "customer_table_id": "tbll2kp7VV9XWnUh",
            "fields": {
                "video_number": "fld3sJtgIJ",
                "customer_link": "fldxjbcxXu",
                "attachment": "fldCPd7OpG",
                "customer_lookup": "fldKUXxWp9",
                "completed_at": DEFAULT_COMPLETED_AT_FIELD_ID,
                "contract": "fldcPu0Opk",
                "customer_name": "fldFhnsI6Z",
            },
        },
        "customers": {},
    }


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
        ) as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            temporary = Path(handle.name)
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink(missing_ok=True)


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise WorkflowError(
            "config_not_found",
            "配置文件不存在，请先运行 --init-config。",
            {"config_path": str(path)},
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise WorkflowError("invalid_config", "配置文件无法读取。", {"detail": str(error)})
    if payload.get("version") != CONFIG_VERSION:
        raise WorkflowError("unsupported_config_version", "配置文件版本不受支持。")
    if not isinstance(payload.get("customers"), dict):
        raise WorkflowError("invalid_config", "customers 必须是 JSON 对象。")
    base = payload.get("base")
    if not isinstance(base, dict) or not isinstance(base.get("fields"), dict):
        raise WorkflowError("invalid_config", "缺少 Base 或字段配置。")
    return payload


def json_from_output(value: str) -> dict[str, Any] | None:
    value = value.strip()
    if not value:
        return None
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    # Multipart uploads may emit plain-text progress lines before the final JSON payload.
    decoder = json.JSONDecoder()
    for index, char in enumerate(value):
        if char != "{":
            continue
        try:
            parsed, end = decoder.raw_decode(value, index)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and not value[end:].strip():
            return parsed
    return None


def safe_lark_error(payload: dict[str, Any] | None, fallback: str) -> dict[str, Any]:
    if not payload:
        return {"message": fallback[-800:]}
    error = payload.get("error")
    if not isinstance(error, dict):
        return {"message": str(payload.get("message") or fallback)[-800:]}
    allowed = ("type", "subtype", "code", "message", "hint", "missing_scopes", "log_id")
    return {key: error[key] for key in allowed if key in error}


@contextmanager
def measure_seconds(target: dict[str, Any], key: str) -> Iterator[None]:
    """Accumulate monotonic elapsed time in a JSON-serializable mapping."""

    started = time.monotonic()
    try:
        yield
    finally:
        target[key] = round(float(target.get(key) or 0.0) + time.monotonic() - started, 3)


class LarkCLI:
    def __init__(self, configured_path: str | None = None):
        portable = runtime_root() / "tools" / "lark-cli.exe"
        candidate = configured_path or (str(portable) if portable.is_file() else None) or shutil.which("lark-cli.cmd") or shutil.which("lark-cli")
        if not candidate:
            raise WorkflowError("lark_cli_not_found", "未找到 lark-cli。")
        self.executable = str(Path(candidate).resolve())
        self.environment = os.environ.copy()
        self.environment["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
        self.environment["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
        self.calls: list[dict[str, Any]] = []
        # Unsafe writes are never retried automatically. Keep the metric explicit
        # so reports can distinguish zero retries from missing instrumentation.
        self.automatic_retries = 0

    @property
    def call_count(self) -> int:
        return len(self.calls)

    @property
    def failure_count(self) -> int:
        return sum(1 for item in self.calls if not item.get("ok"))

    def metrics(self) -> dict[str, Any]:
        operations = Counter(str(item.get("operation") or "unknown") for item in self.calls)
        return {
            "calls": self.call_count,
            "failures": self.failure_count,
            "automatic_retries": self.automatic_retries,
            "duration_seconds": round(sum(float(item.get("duration_seconds") or 0) for item in self.calls), 3),
            "operations": dict(sorted(operations.items())),
        }

    def run(self, arguments: Iterable[str], cwd: Path | None = None) -> dict[str, Any]:
        argument_list = [str(item) for item in arguments]
        argv = [self.executable, *argument_list]
        operation = " ".join(argument_list[:2]) if argument_list else "unknown"
        started = time.monotonic()
        try:
            completed = subprocess.run(
                argv,
                cwd=str(cwd) if cwd else None,
                env=self.environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as error:
            self.calls.append(
                {
                    "operation": operation,
                    "ok": False,
                    "returncode": None,
                    "duration_seconds": round(time.monotonic() - started, 3),
                }
            )
            raise WorkflowError(
                "lark_cli_failed",
                "飞书命令无法启动。",
                {"lark_error": {"message": str(error)[-800:]}},
            ) from error
        payload = json_from_output(completed.stdout) or json_from_output(completed.stderr)
        auth_status_ok = (
            argument_list[:2] == ["auth", "status"]
            and payload is not None
            and payload.get("verified") is True
        )
        if completed.returncode != 0 or not payload or not (payload.get("ok") is True or auth_status_ok):
            self.calls.append(
                {
                    "operation": operation,
                    "ok": False,
                    "returncode": completed.returncode,
                    "duration_seconds": round(time.monotonic() - started, 3),
                }
            )
            fallback = completed.stderr.strip() or completed.stdout.strip() or "lark-cli failed"
            raise WorkflowError(
                "lark_cli_failed",
                "飞书命令执行失败。",
                {"lark_error": safe_lark_error(payload, fallback)},
            )
        if payload.get("identity") not in (None, "user"):
            self.calls.append(
                {
                    "operation": operation,
                    "ok": False,
                    "returncode": completed.returncode,
                    "duration_seconds": round(time.monotonic() - started, 3),
                }
            )
            raise WorkflowError("wrong_identity", "飞书命令没有使用 user 身份。")
        self.calls.append(
            {
                "operation": operation,
                "ok": True,
                "returncode": completed.returncode,
                "duration_seconds": round(time.monotonic() - started, 3),
            }
        )
        return payload


def run_local_intake(arguments: Iterable[str]) -> dict[str, Any]:
    script = Path(__file__).with_name("local_intake.py").resolve()
    completed = subprocess.run(
        [sys.executable, "-X", "utf8", str(script), *[str(item) for item in arguments]],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    payload = json_from_output(completed.stdout) or json_from_output(completed.stderr)
    if completed.returncode != 0 or not payload:
        raise WorkflowError(
            "local_intake_failed",
            "本地扫描或账本命令失败。",
            {"local_error": payload or {"message": completed.stderr[-800:]}},
        )
    return payload


def field_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    data = payload.get("data")
    fields = data.get("fields") if isinstance(data, dict) else None
    if not isinstance(fields, list):
        raise WorkflowError("invalid_lark_response", "字段列表返回格式不正确。")
    return {str(item.get("id")): item for item in fields if isinstance(item, dict) and item.get("id")}


def validate_fields(
    actual: dict[str, dict[str, Any]], expected: dict[str, tuple[str, str]]
) -> None:
    problems: list[dict[str, str]] = []
    for field_id, (name, field_type) in expected.items():
        item = actual.get(field_id)
        if not item:
            problems.append({"field_id": field_id, "problem": "missing"})
            continue
        if item.get("name") != name or item.get("type") != field_type:
            problems.append(
                {
                    "field_id": field_id,
                    "problem": "mismatch",
                    "actual_name": str(item.get("name")),
                    "actual_type": str(item.get("type")),
                }
            )
    if problems:
        raise WorkflowError("schema_changed", "Koala Global 关键字段已变化。", {"fields": problems})


def completed_at_field_id(config: dict[str, Any]) -> str:
    fields = (config.get("base") or {}).get("fields") or {}
    return str(fields.get("completed_at") or DEFAULT_COMPLETED_AT_FIELD_ID)


def completed_at_cell_value(folder_date: str) -> str:
    parsed = date.fromisoformat(folder_date)
    return f"{parsed.isoformat()} 00:00"


def preflight(cli: LarkCLI, config: dict[str, Any], require_completed_at: bool = False) -> dict[str, Any]:
    base = config["base"]
    fields = base["fields"]
    auth = cli.run(["auth", "status", "--json", "--verify"])
    if auth.get("verified") is not True or auth.get("identity") != "user":
        raise WorkflowError("user_auth_invalid", "当前飞书 user 身份未通过验证。")
    cli.run(["base", "+base-get", "--base-token", base["base_token"], "--as", "user", "--format", "json"])
    cli.run(["base", "+base-block-list", "--base-token", base["base_token"], "--as", "user", "--format", "json"])
    video_fields = field_map(
        cli.run(
            [
                "base",
                "+field-list",
                "--base-token",
                base["base_token"],
                "--table-id",
                base["video_table_id"],
                "--limit",
                "200",
                "--as",
                "user",
                "--format",
                "json",
            ]
        )
    )
    customer_fields = field_map(
        cli.run(
            [
                "base",
                "+field-list",
                "--base-token",
                base["base_token"],
                "--table-id",
                base["customer_table_id"],
                "--limit",
                "200",
                "--as",
                "user",
                "--format",
                "json",
            ]
        )
    )
    expected_video_fields: dict[str, tuple[str, str]] = {
        fields["video_number"]: ("视频编号", "auto_number"),
        fields["customer_link"]: ("关联客户", "link"),
        fields["attachment"]: ("视频原件（一条视频一个）", "attachment"),
        fields["customer_lookup"]: ("客户姓名", "lookup"),
    }
    if require_completed_at:
        expected_video_fields[completed_at_field_id(config)] = ("成片完成时间", "datetime")
    validate_fields(video_fields, expected_video_fields)
    validate_fields(
        customer_fields,
        {
            fields["contract"]: ("合同编号", "text"),
            fields["customer_name"]: ("客户主称", "lookup"),
        },
    )
    user = auth.get("identities", {}).get("user", {})
    return {"user_name": user.get("userName"), "open_id": user.get("openId")}


def matrix_records(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    if not isinstance(data, dict):
        raise WorkflowError("invalid_lark_response", "记录返回缺少 data。")
    field_ids = data.get("field_id_list")
    rows = data.get("data")
    record_ids = data.get("record_id_list")
    if not isinstance(field_ids, list) or not isinstance(rows, list) or not isinstance(record_ids, list):
        raise WorkflowError("invalid_lark_response", "记录矩阵返回格式不正确。")
    if len(rows) != len(record_ids):
        raise WorkflowError("invalid_lark_response", "记录矩阵行数与 ID 数量不一致。")
    result: list[dict[str, Any]] = []
    for record_id, row in zip(record_ids, rows):
        if not isinstance(row, list):
            raise WorkflowError("invalid_lark_response", "记录矩阵行格式不正确。")
        result.append(
            {
                "record_id": str(record_id),
                "fields": {str(field_id): value for field_id, value in zip(field_ids, row)},
            }
        )
    return result


def cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, dict):
                parts.append(str(item.get("name") or item.get("text") or item.get("value") or ""))
            else:
                parts.append(str(item))
        return " ".join(part for part in parts if part).strip()
    if isinstance(value, dict):
        return str(value.get("name") or value.get("text") or value.get("value") or "").strip()
    return str(value).strip()


def record_to_customer(record: dict[str, Any], config: dict[str, Any]) -> dict[str, str]:
    fields = config["base"]["fields"]
    return {
        "record_id": record["record_id"],
        "contract_no": cell_text(record["fields"].get(fields["contract"])),
        "customer_name": cell_text(record["fields"].get(fields["customer_name"])),
    }


def extract_contract(folder_name: str) -> str | None:
    patterns = (
        r"(?i)([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d{3,})",
        r"(?i)([A-Z]{2,}\d{4}-\d{3,})",
    )
    for pattern in patterns:
        match = re.search(pattern, folder_name)
        if match:
            return match.group(1).upper()
    return None


def configured_customer(config: dict[str, Any], folder_name: str) -> tuple[str, dict[str, Any]] | None:
    folder_key = intake.normalize_text(folder_name)
    contract_hint = extract_contract(folder_name)
    matches: list[tuple[str, dict[str, Any]]] = []
    for key, value in config["customers"].items():
        if not isinstance(value, dict):
            continue
        aliases = [key, *value.get("aliases", [])]
        name_match = any(intake.normalize_text(str(alias)) == folder_key for alias in aliases)
        contract_match = bool(
            contract_hint
            and intake.normalize_text(str(value.get("contract_no", "")))
            == intake.normalize_text(contract_hint)
        )
        if name_match or contract_match:
            matches.append((key, value))
    if len(matches) > 1:
        raise WorkflowError(
            "ambiguous_customer_mapping",
            "本地客户映射命中多条。",
            {"folder": folder_name, "mapping_keys": [item[0] for item in matches]},
        )
    return matches[0] if matches else None


def search_customer(cli: LarkCLI, config: dict[str, Any], folder_name: str,
                    suggest: bool = True) -> dict[str, str]:
    base = config["base"]
    fields = base["fields"]
    contract_hint = extract_contract(folder_name)
    keyword = contract_hint or folder_name
    search_field = fields["contract"] if contract_hint else fields["customer_name"]
    payload = cli.run(
        [
            "base",
            "+record-search",
            "--base-token",
            base["base_token"],
            "--table-id",
            base["customer_table_id"],
            "--keyword",
            keyword,
            "--search-field",
            search_field,
            "--field-id",
            fields["contract"],
            "--field-id",
            fields["customer_name"],
            "--limit",
            "20",
            "--format",
            "json",
            "--as",
            "user",
        ]
    )
    candidates = [record_to_customer(item, config) for item in matrix_records(payload)]
    if contract_hint:
        candidates = [
            item
            for item in candidates
            if intake.normalize_text(item["contract_no"]) == intake.normalize_text(contract_hint)
        ]
    else:
        folder_key = intake.normalize_text(folder_name)
        candidates = [
            item
            for item in candidates
            if folder_key and folder_key in intake.normalize_text(item["customer_name"])
        ]
    if len(candidates) != 1:
        if not candidates and not contract_hint and suggest:
            suggestions = {}
            try:
                variants = review_rules.name_variants(folder_name, config.get("name_review_groups", []))
            except (ValueError, TypeError) as error:
                raise WorkflowError("invalid_review_config", str(error)) from error
            for variant in variants:
                try:
                    match = search_customer(cli, config, variant, suggest=False)
                    suggestions[match["record_id"]] = match
                except WorkflowError as error:
                    if error.code != "customer_not_unique":
                        raise
                    for item in error.details.get("candidates", []):
                        suggestions[(item["contract_no"], item["customer_name"])] = item
            if suggestions:
                raise WorkflowError("customer_name_review_required",
                    "发现疑似同音字差异；请核对运营系统姓名和合同号，修正客户目录或输入后重新审查。未自动关联或改名。",
                    {"folder": folder_name, "candidates": list(suggestions.values()),
                     "next_action": "correct_name_and_preview"})
        raise WorkflowError(
            "customer_not_unique",
            "客户目录无法唯一匹配飞书客户。",
            {
                "folder": folder_name,
                "contract_hint": contract_hint,
                "candidate_count": len(candidates),
                "candidates": [
                    {"contract_no": item["contract_no"], "customer_name": item["customer_name"]}
                    for item in candidates
                ],
            },
        )
    return candidates[0]


def validate_cached_customer(
    cli: LarkCLI, config: dict[str, Any], folder_name: str, mapping: dict[str, Any]
) -> dict[str, str]:
    record_id = str(mapping.get("record_id") or "")
    contract = str(mapping.get("contract_no") or "")
    if not record_id or not contract:
        raise WorkflowError("incomplete_customer_mapping", "客户映射缺少合同号或记录 ID。", {"folder": folder_name})
    base = config["base"]
    fields = base["fields"]
    payload = cli.run(
        [
            "base",
            "+record-get",
            "--base-token",
            base["base_token"],
            "--table-id",
            base["customer_table_id"],
            "--record-id",
            record_id,
            "--field-id",
            fields["contract"],
            "--field-id",
            fields["customer_name"],
            "--format",
            "json",
            "--as",
            "user",
        ]
    )
    rows = matrix_records(payload)
    if len(rows) != 1:
        raise WorkflowError("stale_customer_mapping", "客户映射指向的记录不存在。", {"folder": folder_name})
    actual = record_to_customer(rows[0], config)
    if intake.normalize_text(actual["contract_no"]) != intake.normalize_text(contract):
        raise WorkflowError(
            "stale_customer_mapping",
            "客户映射中的合同号与飞书记录不一致。",
            {"folder": folder_name, "configured_contract": contract, "actual_contract": actual["contract_no"]},
        )
    return actual


def resolve_customer(
    cli: LarkCLI | None,
    config: dict[str, Any],
    folder_name: str,
    offline: bool,
) -> tuple[dict[str, str], bool]:
    cached = configured_customer(config, folder_name)
    if cached:
        key, mapping = cached
        if offline:
            required = ("record_id", "contract_no", "customer_name")
            if any(not mapping.get(item) for item in required):
                raise WorkflowError("incomplete_customer_mapping", "离线映射信息不完整。", {"folder": folder_name})
            return {
                "record_id": str(mapping["record_id"]),
                "contract_no": str(mapping["contract_no"]),
                "customer_name": str(mapping["customer_name"]),
            }, False
        assert cli is not None
        actual = validate_cached_customer(cli, config, folder_name, mapping)
        mapping.update(actual)
        mapping["validated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        config["customers"][key] = mapping
        return actual, True
    if offline:
        raise WorkflowError("customer_mapping_missing", "离线预览缺少客户映射。", {"folder": folder_name})
    assert cli is not None
    actual = search_customer(cli, config, folder_name)
    config["customers"][folder_name] = {
        **actual,
        "aliases": [],
        "validated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return actual, True


def target_date(value: str, timezone_name: str) -> tuple[str, str]:
    local_now = datetime.now(intake_timezone(timezone_name))
    if value.casefold() in {"today", "今日", "今天"}:
        return local_now.date().isoformat(), f"{local_now.month}.{local_now.day}"
    parts = intake.date_parts(value)
    if not parts:
        raise WorkflowError("invalid_date", "无法识别日期。", {"date": value})
    year, month, day = parts
    year = year or local_now.year
    try:
        parsed = datetime(year, month, day, tzinfo=intake_timezone(timezone_name))
    except ValueError as error:
        raise WorkflowError("invalid_date", "日期无效。", {"date": value, "detail": str(error)})
    return parsed.date().isoformat(), value


def resolve_date_selection(
    args: argparse.Namespace, timezone_name: str
) -> tuple[list[tuple[str, str]], str, str, bool]:
    date_from = getattr(args, "date_from", None)
    date_to = getattr(args, "date_to", None)
    if date_from or date_to:
        if args.date is not None:
            raise WorkflowError("conflicting_date_options", "不能同时使用 --date 与 --from/--to。")
        if not (date_from and date_to):
            raise WorkflowError("incomplete_date_range", "多日批次必须同时提供 --from 和 --to。")
        start_iso, start_hint = target_date(date_from, timezone_name)
        end_iso, end_hint = target_date(date_to, timezone_name)
        start_d = date.fromisoformat(start_iso)
        end_d = date.fromisoformat(end_iso)
        if start_d > end_d:
            raise WorkflowError("invalid_date_range", "开始日期不能晚于结束日期。", {"from": start_iso, "to": end_iso})
        span = (end_d - start_d).days + 1
        if span > MAX_DATE_RANGE_DAYS:
            raise WorkflowError(
                "date_range_too_large",
                f"单次日期范围不能超过 {MAX_DATE_RANGE_DAYS} 天。",
                {"from": start_iso, "to": end_iso, "days": span, "limit": MAX_DATE_RANGE_DAYS},
            )
        if start_d == end_d:
            return [(start_iso, start_hint)], start_iso, start_hint, False
        entries = []
        current = start_d
        while current <= end_d:
            iso = current.isoformat()
            entries.append((iso, iso))
            current += timedelta(days=1)
        return entries, f"{start_iso}..{end_iso}", f"{start_hint}..{end_hint}", True
    iso_date, date_hint = target_date(args.date or "today", timezone_name)
    return [(iso_date, date_hint)], iso_date, date_hint, False


def discover_jobs(root: Path, date_hint: str, ready_marker: str | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not root.exists() or not root.is_dir():
        raise WorkflowError("root_not_found", "成片根目录不存在。", {"root": str(root)})
    jobs: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    customer_dirs = [item for item in intake.visible_directories(root) if not intake.is_hidden(item)]
    customer_dirs.sort(key=lambda item: intake.natural_key(item.name))
    for customer_dir in customer_dirs:
        matches = [
            item
            for item in intake.visible_directories(customer_dir)
            if intake.date_matches(item.name, date_hint)
        ]
        if not matches:
            continue
        if len(matches) != 1:
            issues.append(
                {
                    "type": "ambiguous_date_folder",
                    "customer_folder": customer_dir.name,
                    "folders": [str(item) for item in matches],
                }
            )
            continue
        folder = matches[0].resolve()
        if ready_marker and not (folder / ready_marker).is_file():
            issues.append(
                {
                    "type": "not_ready",
                    "customer_folder": customer_dir.name,
                    "folder": str(folder),
                    "required_marker": ready_marker,
                }
            )
            continue
        videos = [
            item
            for item in folder.iterdir()
            if item.is_file()
            and item.suffix.casefold() in intake.VIDEO_EXTENSIONS
            and not intake.is_hidden(item)
            and not item.name.startswith("~$")
        ]
        if not videos:
            continue
        jobs.append(
            {
                "customer_folder": customer_dir.name,
                "folder": folder,
                "video_count": len(videos),
            }
        )
    return jobs, issues


def visible_videos(folder: Path) -> list[Path]:
    videos = [
        item
        for item in folder.iterdir()
        if item.is_file()
        and item.suffix.casefold() in intake.VIDEO_EXTENSIONS
        and not intake.is_hidden(item)
        and not item.name.startswith("~$")
    ]
    videos.sort(key=lambda item: intake.natural_key(item.name))
    return videos


def fast_all_uploaded(
    jobs: list[dict[str, Any]],
    config: dict[str, Any],
    ledger_override: str | None,
    commit: bool,
) -> list[dict[str, Any]] | None:
    """Return uploaded rows only when every file is an exact local cache hit.

    A cache miss is not an error; it means the normal online preflight and stable
    scan must run. This fast path never creates or modifies the ledger.
    """

    ledger_value = ledger_override or config.get("ledger_path")
    ledger_path = Path(ledger_value).expanduser().resolve() if ledger_value else intake.default_ledger_path()
    try:
        ledger = intake.connect_ledger(ledger_path, create=False)
    except (OSError, sqlite3.DatabaseError):
        return None
    if ledger is None:
        return None

    base = config["base"]
    rows: list[dict[str, Any]] = []
    try:
        for job in jobs:
            cached = configured_customer(config, str(job["customer_folder"]))
            if not cached:
                return None
            _, mapping = cached
            required = ("record_id", "contract_no", "customer_name")
            if any(not mapping.get(key) for key in required):
                return None
            customer = {
                "record_id": str(mapping["record_id"]),
                "contract_no": str(mapping["contract_no"]),
                "customer_name": str(mapping["customer_name"]),
            }
            for path in visible_videos(Path(job["folder"])):
                stat_result = path.stat()
                fingerprint = intake.fingerprint_cache_lookup(
                    ledger, path, stat_result.st_size, stat_result.st_mtime_ns
                )
                if not fingerprint:
                    return None
                existing = intake.ledger_lookup(
                    ledger,
                    base["base_token"],
                    base["video_table_id"],
                    customer["contract_no"],
                    fingerprint,
                )
                if not existing or existing.get("status") != "uploaded":
                    return None
                rows.append(
                    {
                        "customer_folder": job["customer_folder"],
                        "customer_name": customer["customer_name"],
                        "contract_no": customer["contract_no"],
                        "customer_record_id": customer["record_id"],
                        "folder": str(job["folder"]),
                        "folder_date": job.get("date"),
                        "file_name": path.name,
                        "path": str(path.resolve()),
                        "size_bytes": stat_result.st_size,
                        "sha256": fingerprint,
                        "hash_source": "cache",
                        "state": "uploaded",
                        "result": "skipped_uploaded" if commit else "uploaded",
                        "record_id": existing.get("record_id"),
                        "video_number": existing.get("video_number"),
                    }
                )
    except (OSError, sqlite3.DatabaseError):
        return None
    finally:
        ledger.close()
    return rows or None


def scan_job(
    job: dict[str, Any],
    customer: dict[str, str],
    config: dict[str, Any],
    date_hint: str,
    ledger_override: str | None,
    stability_override: float | None,
) -> list[dict[str, Any]]:
    base = config["base"]
    stability = config.get("stability_seconds", 2.0) if stability_override is None else stability_override
    arguments = [
        "scan",
        "--folder",
        str(job["folder"]),
        "--customer",
        customer["customer_name"],
        "--contract",
        customer["contract_no"],
        "--date",
        date_hint,
        "--base-token",
        base["base_token"],
        "--table-id",
        base["video_table_id"],
        "--stability-seconds",
        str(stability),
    ]
    ledger = ledger_override or config.get("ledger_path")
    if ledger:
        arguments.extend(["--ledger", str(ledger)])
    payload = run_local_intake(arguments)
    if payload.get("ok") is not True:
        raise WorkflowError("scan_failed", "本地视频扫描失败。", {"scan": payload})
    result: list[dict[str, Any]] = []
    for item in payload.get("files", []):
        row = {
            "customer_folder": job["customer_folder"],
            "customer_name": customer["customer_name"],
            "contract_no": customer["contract_no"],
            "customer_record_id": customer["record_id"],
            "folder": str(job["folder"]),
            "folder_date": job.get("date"),
            "file_name": item.get("name"),
            "path": item.get("path"),
            "size_bytes": item.get("size_bytes"),
            "mtime_ns": item.get("mtime_ns"),
            "sha256": item.get("sha256"),
            "hash_source": item.get("hash_source"),
            "state": item.get("state"),
            "result": item.get("state"),
            "record_id": (item.get("ledger") or {}).get("record_id"),
            "video_number": (item.get("ledger") or {}).get("video_number"),
        }
        result.append(row)
    return result


def ledger_arguments(config: dict[str, Any], row: dict[str, Any], override: str | None) -> list[str]:
    base = config["base"]
    arguments = [
        "--base-token",
        base["base_token"],
        "--table-id",
        base["video_table_id"],
        "--contract",
        row["contract_no"],
        "--sha256",
        row["sha256"],
    ]
    ledger = override or config.get("ledger_path")
    if ledger:
        arguments.extend(["--ledger", str(ledger)])
    return arguments


def reserve(config: dict[str, Any], row: dict[str, Any], ledger: str | None) -> None:
    run_local_intake(
        [
            "reserve",
            *ledger_arguments(config, row, ledger),
            "--size-bytes",
            str(row["size_bytes"]),
            "--file-name",
            row["file_name"],
            "--source-path",
            row["path"],
        ]
    )


def mark_created(config: dict[str, Any], row: dict[str, Any], ledger: str | None) -> None:
    run_local_intake(
        [
            "mark-created",
            *ledger_arguments(config, row, ledger),
            "--customer-record-id",
            row["customer_record_id"],
            "--record-id",
            row["record_id"],
        ]
    )


def mark_uploaded(config: dict[str, Any], row: dict[str, Any], ledger: str | None) -> None:
    run_local_intake(
        [
            "mark-uploaded",
            *ledger_arguments(config, row, ledger),
            "--record-id",
            row["record_id"],
            "--video-number",
            row["video_number"],
        ]
    )


def recursively_collect_ids(value: Any, key: str) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for child_key, child_value in value.items():
            if child_key == key:
                if isinstance(child_value, list):
                    found.extend(str(item) for item in child_value if item)
                elif child_value:
                    found.append(str(child_value))
            found.extend(recursively_collect_ids(child_value, key))
    elif isinstance(value, list):
        for item in value:
            found.extend(recursively_collect_ids(item, key))
    return found


def create_record(
    cli: LarkCLI,
    config: dict[str, Any],
    customer_record_id: str,
    completed_at: str | None = None,
) -> str:
    base = config["base"]
    fields = base["fields"]
    record_fields: dict[str, Any] = {fields["customer_link"]: [{"id": customer_record_id}]}
    if completed_at:
        record_fields[completed_at_field_id(config)] = completed_at
    body = json.dumps(record_fields, ensure_ascii=False, separators=(",", ":"))
    payload = cli.run(
        [
            "base",
            "+record-upsert",
            "--base-token",
            base["base_token"],
            "--table-id",
            base["video_table_id"],
            "--json",
            body,
            "--as",
            "user",
            "--format",
            "json",
        ]
    )
    created_flags = recursively_collect_ids(payload.get("data"), "created")
    if created_flags and not any(item.casefold() == "true" for item in created_flags):
        raise WorkflowError("record_create_uncertain", "飞书没有明确确认记录已创建。")
    record_ids = set(recursively_collect_ids(payload.get("data"), "record_id_list"))
    record_ids.update(recursively_collect_ids(payload.get("data"), "record_id"))
    record_ids = {item for item in record_ids if item.startswith("rec")}
    if len(record_ids) != 1:
        raise WorkflowError(
            "record_create_uncertain",
            "飞书创建响应没有返回唯一记录 ID。",
            {"record_id_count": len(record_ids)},
        )
    return next(iter(record_ids))


def verify_local_snapshot(row: dict[str, Any]) -> None:
    try:
        path = Path(row["path"])
        current = path.stat()
        if folder_layout.is_link(path) or current.st_size != row["size_bytes"] or current.st_mtime_ns != row.get("mtime_ns"):
            raise WorkflowError("file_changed", "成片在扫描后发生变化；未继续处理，请等待导出完成。")
    except OSError as error:
        raise WorkflowError("file_unavailable", "成片在扫描后不可读取。") from error


TRANSIENT_ATTACHMENT_NOT_FOUND_CODE = 800030302
ATTACHMENT_RETRY_DELAYS_SECONDS = (2.0, 4.0)


def is_transient_attachment_not_found(error: WorkflowError) -> bool:
    if error.code != "lark_cli_failed":
        return False
    lark_error = error.details.get("lark_error")
    if not isinstance(lark_error, dict):
        return False
    code = lark_error.get("code")
    return code == TRANSIENT_ATTACHMENT_NOT_FOUND_CODE or str(code) == str(TRANSIENT_ATTACHMENT_NOT_FOUND_CODE)


def upload_attachment_with_guarded_retry(
    cli: LarkCLI,
    config: dict[str, Any],
    row: dict[str, Any],
    retry_delays: tuple[float, ...] = ATTACHMENT_RETRY_DELAYS_SECONDS,
) -> str | None:
    """Upload one attachment; on transient 800030302 not_found, re-verify before retrying.

    Never recreates a record and never blindly re-uploads without first checking
    that the target record exists, matches the customer, and still has no attachment.
    Returns a verified video_number if a pre-retry check proves the attachment landed.
    """

    try:
        upload_attachment(cli, config, row)
        return None
    except WorkflowError as first_error:
        if not is_transient_attachment_not_found(first_error):
            raise
        last_error: WorkflowError = first_error
        for delay in retry_delays:
            if delay > 0:
                time.sleep(delay)
            try:
                recovered = verify_uploaded(cli, config, row, allow_empty=True)
            except WorkflowError as verify_error:
                if is_transient_attachment_not_found(verify_error):
                    last_error = verify_error
                    continue
                raise
            if recovered:
                return recovered
            cli.automatic_retries += 1
            try:
                upload_attachment(cli, config, row)
                return None
            except WorkflowError as retry_error:
                if not is_transient_attachment_not_found(retry_error):
                    raise
                last_error = retry_error
        raise last_error


def upload_attachment(cli: LarkCLI, config: dict[str, Any], row: dict[str, Any]) -> None:
    verify_local_snapshot(row)
    path = Path(row["path"])
    if UNSAFE_CMD_NAME.search(path.name):
        raise WorkflowError("unsafe_file_name", "文件名包含不安全的命令字符。", {"file_name": path.name})
    base = config["base"]
    cli.run(
        [
            "base",
            "+record-upload-attachment",
            "--base-token",
            base["base_token"],
            "--table-id",
            base["video_table_id"],
            "--record-id",
            row["record_id"],
            "--field-id",
            base["fields"]["attachment"],
            "--file",
            f"./{path.name}",
            "--as",
            "user",
            "--format",
            "json",
        ],
        cwd=path.parent,
    )


def normalize_attachment_cell(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if isinstance(value, dict):
        value = [value]
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def linked_record_ids(value: Any) -> set[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return set()
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return set()
    return {str(item.get("id")) for item in value if isinstance(item, dict) and item.get("id")}


def verify_uploaded(
    cli: LarkCLI,
    config: dict[str, Any],
    row: dict[str, Any],
    allow_empty: bool = False,
    expected_completed_date: str | None = None,
) -> str | None:
    base = config["base"]
    fields = base["fields"]
    argv = [
        "base",
        "+record-get",
        "--base-token",
        base["base_token"],
        "--table-id",
        base["video_table_id"],
        "--record-id",
        row["record_id"],
        "--field-id",
        fields["video_number"],
        "--field-id",
        fields["customer_link"],
        "--field-id",
        fields["customer_lookup"],
        "--field-id",
        fields["attachment"],
    ]
    completed_fid = completed_at_field_id(config)
    if expected_completed_date:
        argv.extend(["--field-id", completed_fid])
    argv.extend(["--format", "json", "--as", "user"])
    payload = cli.run(argv)
    records = matrix_records(payload)
    if len(records) != 1:
        raise WorkflowError("upload_verification_failed", "附件回查没有返回唯一记录。")
    cells = records[0]["fields"]
    links = linked_record_ids(cells.get(fields["customer_link"]))
    if links != {row["customer_record_id"]}:
        raise WorkflowError("upload_verification_failed", "关联客户与本批次客户不一致。")
    if expected_completed_date:
        actual_completed = cell_text(cells.get(completed_fid))
        if not actual_completed.startswith(expected_completed_date):
            raise WorkflowError(
                "upload_verification_failed",
                "成片完成时间回查与预期文件夹日期不一致。",
                {"expected_date": expected_completed_date, "actual": actual_completed},
            )
    attachments = normalize_attachment_cell(cells.get(fields["attachment"]))
    if allow_empty and not attachments:
        return None
    if len(attachments) != 1:
        raise WorkflowError(
            "upload_verification_failed",
            "附件数量不是一条。",
            {"attachment_count": len(attachments)},
        )
    attachment = attachments[0]
    if str(attachment.get("name")) != row["file_name"] or int(attachment.get("size", -1)) != int(row["size_bytes"]):
        raise WorkflowError("upload_verification_failed", "附件名称或大小与本地文件不一致。")
    links = linked_record_ids(cells.get(fields["customer_link"]))
    if links != {row["customer_record_id"]}:
        raise WorkflowError("upload_verification_failed", "关联客户与本批次客户不一致。")
    video_number = cell_text(cells.get(fields["video_number"]))
    if not video_number:
        raise WorkflowError("upload_verification_failed", "回查未取得视频编号。")
    return video_number


def append_csv(log_dir: Path, report: dict[str, Any]) -> Path:
    path = log_dir / "daily-summary.csv"
    fields = [
        "run_id",
        "started_at",
        "mode",
        "date",
        "customer_folder",
        "customer_name",
        "contract_no",
        "file_name",
        "size_bytes",
        "hash_source",
        "state",
        "result",
        "record_id",
        "video_number",
        "message",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists()
    encoding = "utf-8" if exists else "utf-8-sig"
    with path.open("a", encoding=encoding, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        for item in report.get("files", []):
            writer.writerow(
                {
                    "run_id": report["run_id"],
                    "started_at": report["started_at"],
                    "mode": report["mode"],
                    "date": item.get("folder_date") or report["date"],
                    **item,
                }
            )
    return path


def append_run_metrics_csv(log_dir: Path, report: dict[str, Any]) -> Path:
    """Append one batch-level row without changing the legacy daily-summary schema."""

    path = log_dir / "run-metrics.csv"
    fields = [
        "run_id",
        "started_at",
        "mode",
        "date",
        "ok",
        "customers",
        "videos",
        "total_bytes",
        "uploaded_now",
        "uploaded_bytes",
        "duration_seconds",
        "average_seconds_per_uploaded_video",
        "lark_cli_calls",
        "lark_cli_failures",
        "automatic_retries",
        "lark_cli_duration_seconds",
        "local_scan_calls",
        "local_ledger_calls",
        "discovery_seconds",
        "preflight_seconds",
        "customer_resolution_seconds",
        "scan_seconds",
        "upload_processing_seconds",
    ]
    summary = report.get("summary") or {}
    metrics = report.get("metrics") or {}
    lark = metrics.get("lark") or {}
    local = metrics.get("local") or {}
    phases = metrics.get("phases_seconds") or {}
    results = summary.get("results") or {}
    row = {
        "run_id": report.get("run_id"),
        "started_at": report.get("started_at"),
        "mode": report.get("mode"),
        "date": report.get("date"),
        "ok": report.get("ok"),
        "customers": summary.get("customers", 0),
        "videos": summary.get("videos", 0),
        "total_bytes": summary.get("total_bytes", 0),
        "uploaded_now": results.get("uploaded_now", 0),
        "uploaded_bytes": summary.get("uploaded_bytes", 0),
        "duration_seconds": report.get("duration_seconds", 0),
        "average_seconds_per_uploaded_video": summary.get("average_seconds_per_uploaded_video", 0),
        "lark_cli_calls": lark.get("calls", 0),
        "lark_cli_failures": lark.get("failures", 0),
        "automatic_retries": lark.get("automatic_retries", 0),
        "lark_cli_duration_seconds": lark.get("duration_seconds", 0),
        "local_scan_calls": local.get("scan_calls", 0),
        "local_ledger_calls": local.get("ledger_calls", 0),
        "discovery_seconds": phases.get("discovery", 0),
        "preflight_seconds": phases.get("preflight", 0),
        "customer_resolution_seconds": phases.get("customer_resolution", 0),
        "scan_seconds": phases.get("scan", 0),
        "upload_processing_seconds": phases.get("upload_processing", 0),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists()
    encoding = "utf-8" if exists else "utf-8-sig"
    with path.open("a", encoding=encoding, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerow(row)
    return path


def append_video_metrics_csv(log_dir: Path, report: dict[str, Any]) -> Path:
    """Append per-video timings and transfer counters for future analysis."""

    path = log_dir / "video-metrics.csv"
    fields = [
        "run_id",
        "started_at",
        "date",
        "mode",
        "customer_name",
        "contract_no",
        "file_name",
        "size_bytes",
        "result",
        "record_id",
        "video_number",
        "processing_seconds",
        "record_create_seconds",
        "attachment_upload_seconds",
        "verification_seconds",
        "ledger_seconds",
        "lark_cli_seconds",
        "lark_cli_calls",
        "lark_cli_failures",
        "automatic_retries",
        "attachment_bytes_attempted",
        "attachment_bytes_uploaded",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists()
    encoding = "utf-8" if exists else "utf-8-sig"
    with path.open("a", encoding=encoding, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        for item in report.get("files", []):
            writer.writerow(
                {
                    "run_id": report.get("run_id"),
                    "started_at": report.get("started_at"),
                    "date": item.get("folder_date") or report.get("date"),
                    "mode": report.get("mode"),
                    **item,
                }
            )
    return path


def write_report(config: dict[str, Any], report: dict[str, Any], override: str | None) -> str:
    log_dir_value = override or config.get("log_dir")
    log_dir = Path(log_dir_value).expanduser().resolve() if log_dir_value else default_log_dir()
    day_dir = log_dir / "ranges" if report.get("dates") else log_dir / report["date"]
    report_path = day_dir / f"{report['run_id']}.json"
    report["report_path"] = str(report_path)
    report["csv_path"] = str(log_dir / "daily-summary.csv")
    report["run_metrics_path"] = str(log_dir / "run-metrics.csv")
    report["video_metrics_path"] = str(log_dir / "video-metrics.csv")
    atomic_write_json(report_path, report)
    append_csv(log_dir, report)
    append_run_metrics_csv(log_dir, report)
    append_video_metrics_csv(log_dir, report)
    return str(report_path)


def update_counts(report: dict[str, Any]) -> None:
    results = Counter(str(item.get("result") or "unknown") for item in report.get("files", []))
    uploaded_rows = [item for item in report.get("files", []) if item.get("result") == "uploaded_now"]
    uploaded_bytes = sum(
        int(item.get("attachment_bytes_uploaded") or 0) for item in report.get("files", [])
    )
    processing_seconds = sum(float(item.get("processing_seconds") or 0) for item in uploaded_rows)
    report["summary"] = {
        "customers": len({item.get("customer_folder") for item in report.get("files", [])}),
        "videos": len(report.get("files", [])),
        "total_bytes": sum(int(item.get("size_bytes") or 0) for item in report.get("files", [])),
        "results": dict(sorted(results.items())),
        "hash_cache_hits": sum(1 for item in report.get("files", []) if item.get("hash_source") == "cache"),
        "uploaded_bytes": uploaded_bytes,
        "average_seconds_per_uploaded_video": (
            round(processing_seconds / len(uploaded_rows), 3) if uploaded_rows else 0
        ),
    }
    lark = (report.get("metrics") or {}).get("lark") or {}
    report["summary"].update(
        {
            "lark_cli_calls": int(lark.get("calls") or 0),
            "lark_cli_failures": int(lark.get("failures") or 0),
            "automatic_retries": int(lark.get("automatic_retries") or 0),
        }
    )


def compact_result(report: dict[str, Any]) -> dict[str, Any]:
    result = {
        "ok": report.get("ok"),
        "status": report.get("status"),
        "message": report.get("message"),
        "run_id": report.get("run_id"),
        "mode": report.get("mode"),
        "date": report.get("date"),
        "align_folder_date": bool(report.get("align_folder_date")),
        "root": report.get("root"),
        "identity": report.get("identity"),
        "summary": report.get("summary"),
        "metrics": report.get("metrics"),
        "issues": report.get("issues"),
        "error": report.get("error"),
        "review": report.get("review"),
        "files": [
            {
                "date": item.get("folder_date") or report.get("date"),
                "customer": item.get("customer_name") or item.get("customer_folder"),
                "contract": item.get("contract_no"),
                "file": item.get("file_name"),
                "result": item.get("result"),
                "video_number": item.get("video_number"),
                "record_id": item.get("record_id"),
                "message": item.get("message"),
                "processing_seconds": item.get("processing_seconds"),
                "attachment_upload_seconds": item.get("attachment_upload_seconds"),
                "lark_cli_calls": item.get("lark_cli_calls"),
            }
            for item in report.get("files", [])
        ],
        "report_path": report.get("report_path"),
    }
    if report.get("dates"):
        result["dates"] = report["dates"]
    return result


def execute_unlocked(args: argparse.Namespace, config_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if args.init_config:
        if config_path.exists():
            raise WorkflowError("config_exists", "配置文件已存在，未覆盖。", {"config_path": str(config_path)})
        if not args.root:
            raise WorkflowError(
                "root_required_for_init",
                "首次配置必须指定这台电脑自己的成片根目录，禁止沿用技能制作者的盘符。",
                {
                    "hint": "使用 --init-config --root <本机绝对路径>，例如 D:\\TTOC成片。",
                    "recommended": [r"D:\TTOC成片", r"E:\TTOC成片"],
                },
            )
        root_path = Path(args.root).expanduser()
        if not root_path.is_absolute():
            raise WorkflowError(
                "root_must_be_absolute",
                "成片根目录必须是本机绝对路径。",
                {"root": str(root_path)},
            )
        root_path = root_path.resolve()
        if not root_path.exists() or not root_path.is_dir():
            raise WorkflowError(
                "root_not_ready",
                "成片根目录不存在或不是文件夹；请先创建并确认可读写。",
                {"root": str(root_path)},
            )
        config = default_config()
        config["root"] = str(root_path)
        folder_layout.validate_layout(args.layout or folder_layout.DEFAULT_LAYOUT)
        config["layout"] = args.layout or folder_layout.DEFAULT_LAYOUT
        atomic_write_json(config_path, config)
        return config, {
            "ok": True,
            "initialized": True,
            "config_path": str(config_path),
            "message": "配置已创建；未执行扫描或上传。",
        }

    config = load_config(config_path)
    if args.commit and args.offline:
        raise WorkflowError("offline_commit_forbidden", "离线模式禁止上传。")
    timezone_name = str(config.get("timezone") or "Asia/Shanghai")
    date_entries, report_date, date_hint, is_range = resolve_date_selection(args, timezone_name)
    if args.folder and is_range:
        raise WorkflowError("folder_with_date_range", "指定单个 --folder 时不能使用多日范围 --from/--to。")
    align_folder_date = bool(getattr(args, "align_folder_date", False) or config.get("align_folder_date", False))
    local_now = datetime.now(intake_timezone(timezone_name))
    report: dict[str, Any] = {
        "ok": False,
        "run_id": f"{local_now:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}",
        "mode": "upload" if args.commit else "preview",
        "date": report_date,
        "date_hint": date_hint,
        "align_folder_date": align_folder_date,
        "started_at": local_now.isoformat(timespec="seconds"),
        "root": "",
        "identity": None,
        "issues": [],
        "files": [],
    }
    if is_range:
        report["dates"] = [item[0] for item in date_entries]
    phases: dict[str, Any] = {}
    local_metrics: dict[str, Any] = {"scan_calls": 0, "ledger_calls": 0, "fast_ledger_checks": 0}
    cli: LarkCLI | None = None
    start = time.monotonic()
    try:
        root_value = args.root or config.get("root")
        if not root_value:
            raise WorkflowError("root_missing", "配置中缺少成片根目录。")
        root = Path(root_value).expanduser().resolve()
        report["root"] = str(root)
        ready_marker = config.get("ready_marker")
        with measure_seconds(phases, "discovery"):
            try:
                if args.folder:
                    explicit_date, explicit_hint = date_entries[0]
                    if align_folder_date and args.date is None and not getattr(args, "date_from", None):
                        folder_parts = intake.date_parts(Path(args.folder).name)
                        if not folder_parts:
                            raise WorkflowError(
                                "align_date_ambiguous",
                                "使用 --folder 且启用 --align-folder-date 时，请明确提供 --date。",
                                {"folder": args.folder},
                            )
                        yr, mo, dy = folder_parts
                        explicit_date = date(yr or local_now.year, mo, dy).isoformat()
                        explicit_hint = explicit_date
                    jobs, issues = folder_layout.explicit_folder(root, args.folder, args.customer)
                    for job in jobs:
                        job["date"] = explicit_date
                        job["date_hint"] = explicit_hint
                else:
                    jobs = []
                    issues = []
                    layout_value = args.layout or config.get("layout", folder_layout.DEFAULT_LAYOUT)
                    for day_iso, day_hint in date_entries:
                        day_jobs, day_issues = folder_layout.discover(root, day_iso, ready_marker, layout_value)
                        for job in day_jobs:
                            job["date"] = day_iso
                            job["date_hint"] = day_hint
                        if is_range:
                            for issue in day_issues:
                                issue["date"] = day_iso
                        jobs.extend(day_jobs)
                        issues.extend(day_issues)
                    if args.customer:
                        discovered_labels = sorted({job["customer_folder"] for job in jobs})
                        requested = configured_customer(config, args.customer)
                        def selected(job):
                            if intake.normalize_text(job["customer_folder"]) == intake.normalize_text(args.customer):
                                return True
                            candidate = configured_customer(config, job["customer_folder"])
                            return bool(requested and candidate and requested[1]["record_id"] == candidate[1]["record_id"])
                        jobs = [job for job in jobs if selected(job)]
                        if not jobs:
                            try:
                                variants = review_rules.name_variants(args.customer, config.get("name_review_groups", []))
                            except (ValueError, TypeError) as error:
                                raise WorkflowError("invalid_review_config", str(error)) from error
                            possible = [label for label in discovered_labels if label in variants]
                            raise WorkflowError("customer_folder_not_found", "未唯一定位客户目录，请核对输入或提供 --folder 与 --customer；本地候选不代表飞书客户已核验。",
                                                {"input": args.customer, "local_folder_candidates": possible})
                # Avoid linked media escaping a user-approved directory.
                for job in jobs:
                    for media in Path(job["folder"]).iterdir():
                        if media.suffix.lower() in intake.VIDEO_EXTENSIONS and folder_layout.is_link(media):
                            raise ValueError("视频文件为链接，请提供真实文件路径。")
            except WorkflowError:
                raise
            except (ValueError, OSError) as error:
                raise WorkflowError("layout_invalid", str(error)) from error
        report["issues"].extend(issues)
        blocking_issues = [item for item in issues if item.get("type") == "ambiguous_date_folder"]
        if blocking_issues:
            raise WorkflowError("ambiguous_date_folders", "存在多个匹配日期的目录。")

        if not jobs:
            report["identity"] = {"mode": "not_checked", "reason": "no_local_videos"}
            report["status"] = "no_local_videos"
            report["message"] = (
                "本地未发现该日期范围内待处理视频，未连接飞书。"
                if is_range
                else "本地未发现当天待处理视频，未连接飞书。"
            )
            raise LocalNoOp()

        local_metrics["fast_ledger_checks"] += 1
        uploaded_rows = fast_all_uploaded(jobs, config, args.ledger, args.commit)
        if uploaded_rows is not None:
            report["files"] = uploaded_rows
            report["identity"] = {"mode": "not_checked", "reason": "all_already_uploaded"}
            report["status"] = "all_already_uploaded"
            report["message"] = "所有本地视频均已在本机账本中确认上传，未连接飞书。"
            raise LocalNoOp()

        if not args.offline:
            cli = LarkCLI(config.get("lark_cli"))
            with measure_seconds(phases, "preflight"):
                report["identity"] = (
                    preflight(cli, config, require_completed_at=True)
                    if align_folder_date
                    else preflight(cli, config)
                )
        else:
            report["identity"] = {"mode": "offline"}

        mapping_changed = False
        resolved_jobs: list[tuple[dict[str, Any], dict[str, str]]] = []
        resolved_customers = {}
        with measure_seconds(phases, "customer_resolution"):
            for job in jobs:
                key = job["customer_folder"]
                if key not in resolved_customers:
                    resolved_customers[key] = resolve_customer(cli, config, key, args.offline)
                customer, changed = resolved_customers[key]
                mapping_changed = mapping_changed or changed
                resolved_jobs.append((job, customer))
        if mapping_changed and config.get("auto_cache_customers", True):
            atomic_write_json(config_path, config)

        for job, customer in resolved_jobs:
            local_metrics["scan_calls"] += 1
            with measure_seconds(phases, "scan"):
                report["files"].extend(
                    scan_job(
                        job,
                        customer,
                        config,
                        str(job.get("date_hint") or date_hint),
                        args.ledger,
                        args.stability_seconds,
                    )
                )

        blocking_states = {"unstable", "too_large", "unreadable", "planned"}
        blocked = [item for item in report["files"] if item.get("state") in blocking_states]
        if blocked:
            raise WorkflowError(
                "batch_blocked",
                "批次包含不稳定、过大、不可读或待人工核对的文件，未开始写入。",
                {"blocked_files": [item.get("file_name") for item in blocked]},
            )

        try:
            report["review"] = review_rules.review_batch(report, config)
        except (ValueError, TypeError) as error:
            raise WorkflowError("invalid_review_config", str(error)) from error
        approval = getattr(args, "approve_review", None)
        if approval and approval != report["review"]["token"]:
            raise WorkflowError("review_changed", "文件清单、客户或配置已变化，旧确认失效。请重新审查。")
        if args.commit and report["review"]["required"] and not approval:
            raise WorkflowError("batch_review_required", "本批数量或大小异常，请展示明细并取得确认后再上传。",
                                {"next_action": "show_report_and_request_confirmation"})

        if args.commit:
            assert cli is not None
            completed_fingerprints = {}
            with measure_seconds(phases, "upload_processing"):
                for row in report["files"]:
                    row.update(
                        {
                            "processing_seconds": 0,
                            "record_create_seconds": 0,
                            "attachment_upload_seconds": 0,
                            "verification_seconds": 0,
                            "ledger_seconds": 0,
                            "lark_cli_seconds": 0,
                            "lark_cli_calls": 0,
                            "lark_cli_failures": 0,
                            "automatic_retries": 0,
                            "local_ledger_calls": 0,
                            "attachment_bytes_attempted": 0,
                            "attachment_bytes_uploaded": 0,
                        }
                    )
                    if row["state"] == "uploaded":
                        row["result"] = "skipped_uploaded"
                        continue
                    fingerprint_key = (row["contract_no"], row["sha256"])
                    if fingerprint_key in completed_fingerprints:
                        previous = completed_fingerprints[fingerprint_key]
                        row.update(result="skipped_duplicate_batch", record_id=previous["record_id"],
                                   video_number=previous["video_number"])
                        continue
                    call_start = cli.call_count
                    failure_start = cli.failure_count
                    retry_start = cli.automatic_retries
                    try:
                        with measure_seconds(row, "processing_seconds"):
                            verify_local_snapshot(row)
                            if row["state"] == "new":
                                local_metrics["ledger_calls"] += 1
                                row["local_ledger_calls"] += 1
                                with measure_seconds(row, "ledger_seconds"):
                                    reserve(config, row, args.ledger)
                                with measure_seconds(row, "record_create_seconds"):
                                    if align_folder_date:
                                        row["completed_at"] = completed_at_cell_value(str(row["folder_date"]))
                                        row["record_id"] = create_record(
                                            cli, config, row["customer_record_id"], completed_at=row["completed_at"]
                                        )
                                    else:
                                        row["record_id"] = create_record(cli, config, row["customer_record_id"])
                                local_metrics["ledger_calls"] += 1
                                row["local_ledger_calls"] += 1
                                with measure_seconds(row, "ledger_seconds"):
                                    mark_created(config, row, args.ledger)
                            elif row["state"] != "record_created":
                                raise WorkflowError(
                                    "unexpected_state",
                                    "出现无法处理的本地状态。",
                                    {"state": row["state"]},
                                )
                            recovered = None
                            if row["state"] == "record_created":
                                recovered = verify_uploaded(cli, config, row, allow_empty=True)
                            if recovered:
                                row["video_number"] = recovered
                            else:
                                row["attachment_bytes_attempted"] = int(row.get("size_bytes") or 0)
                                with measure_seconds(row, "attachment_upload_seconds"):
                                    pre_verified = upload_attachment_with_guarded_retry(cli, config, row)
                                row["attachment_bytes_uploaded"] = int(row.get("size_bytes") or 0)
                                if pre_verified:
                                    row["video_number"] = pre_verified
                                else:
                                    with measure_seconds(row, "verification_seconds"):
                                        if align_folder_date and row["state"] == "new":
                                            row["video_number"] = verify_uploaded(
                                                cli,
                                                config,
                                                row,
                                                expected_completed_date=str(row["folder_date"]),
                                            )
                                        else:
                                            row["video_number"] = verify_uploaded(cli, config, row)
                            local_metrics["ledger_calls"] += 1
                            row["local_ledger_calls"] += 1
                            with measure_seconds(row, "ledger_seconds"):
                                mark_uploaded(config, row, args.ledger)
                            row["result"] = "recovered_verified" if recovered else "uploaded_now"
                            completed_fingerprints[fingerprint_key] = row
                    except WorkflowError as error:
                        row["result"] = "failed"
                        row["message"] = error.message
                        raise
                    finally:
                        recent_calls = cli.calls[call_start:]
                        row["lark_cli_calls"] = cli.call_count - call_start
                        row["lark_cli_failures"] = cli.failure_count - failure_start
                        row["automatic_retries"] = cli.automatic_retries - retry_start
                        row["lark_cli_seconds"] = round(
                            sum(float(item.get("duration_seconds") or 0) for item in recent_calls), 3
                        )

        report["ok"] = True
        report["status"] = "completed"
    except LocalNoOp:
        report["ok"] = True
    except WorkflowError as error:
        report["error"] = error.as_dict()
        report["ok"] = False
    finally:
        report["finished_at"] = datetime.now(intake_timezone(timezone_name)).isoformat(timespec="seconds")
        report["duration_seconds"] = round(time.monotonic() - start, 3)
        report["metrics"] = {
            "phases_seconds": phases,
            "lark": (
                cli.metrics()
                if cli is not None
                else {
                    "calls": 0,
                    "failures": 0,
                    "automatic_retries": 0,
                    "duration_seconds": 0,
                    "operations": {},
                }
            ),
            "local": local_metrics,
        }
        update_counts(report)
        try:
            write_report(config, report, args.log_dir)
        except Exception as error:
            report["log_error"] = str(error)
    return config, compact_result(report)


def execute(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
    config_path = Path(args.config).expanduser().resolve() if args.config else default_config_path()
    if args.init_config:
        return execute_unlocked(args, config_path)
    lock_path = config_path.parent / "batch-intake.lock"
    with single_run_lock(lock_path, args):
        return execute_unlocked(args, config_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="Runtime config JSON; defaults under LOCALAPPDATA")
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="Create config and exit; requires --root on first setup",
    )
    parser.add_argument("--root", help="Override configured root directory")
    parser.add_argument("--layout", help="Explicit template, e.g. {date}/{customer}")
    parser.add_argument("--folder", help="Exact video folder under the configured root; requires --customer")
    parser.add_argument("--customer", help="Exact folder label, cached alias or contract; never fuzzy matching")
    parser.add_argument("--summary-only", action="store_true", help="Return customer counts; full details stay in the local report")
    parser.add_argument("--date", default=None, help="today, M.D, YYYY-M-D, or YYYY.M.D (defaults to today when --from/--to omitted)")
    parser.add_argument("--from", dest="date_from", help="Range start date (requires --to; max 31 days)")
    parser.add_argument("--to", dest="date_to", help="Range end date (requires --from; max 31 days)")
    parser.add_argument(
        "--align-folder-date",
        action="store_true",
        help="Write the matched folder date into 成片完成时间 on record creation (opt-in)",
    )
    parser.add_argument("--commit", action="store_true", help="Create Base records and upload attachments")
    parser.add_argument("--approve-review", help="Exact review token, only after user confirms that manifest")
    parser.add_argument("--offline", action="store_true", help="Preview with cached customer mappings and no Lark calls")
    parser.add_argument("--ledger", help="Override local SQLite ledger path")
    parser.add_argument("--log-dir", help="Override run log directory")
    parser.add_argument("--stability-seconds", type=float, help="Override file stability delay")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        _, result = execute(args)
        if args.summary_only and "files" in result:
            grouped = {}
            by_date = {}
            for row in result["files"]:
                counts = grouped.setdefault(row["customer"], {})
                counts[row["result"]] = counts.get(row["result"], 0) + 1
                if result.get("dates"):
                    day_group = by_date.setdefault(row.get("date") or result.get("date"), {})
                    day_counts = day_group.setdefault(row["customer"], {})
                    day_counts[row["result"]] = day_counts.get(row["result"], 0) + 1
            result["by_customer"] = grouped
            if result.get("dates"):
                result["by_date"] = by_date
            result["attention"] = [row for row in result["files"] if row["result"] in ("failed", "planned", "record_created")]
            del result["files"]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if result.get("ok") else 2)
    except WorkflowError as error:
        print(json.dumps({"ok": False, "error": error.as_dict()}, ensure_ascii=False, indent=2))
        raise SystemExit(2)
    except KeyboardInterrupt:
        print(json.dumps({"ok": False, "error": {"code": "interrupted"}}, ensure_ascii=False, indent=2))
        raise SystemExit(130)


if __name__ == "__main__":
    main()
