#!/usr/bin/env python3
"""Aggregate TTOC upload, runtime, and telemetry metrics from local JSON logs."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


try:
    TIMEZONE = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:
    TIMEZONE = timezone(timedelta(hours=8))


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def default_log_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    root = Path(local) if local else Path.home() / ".local" / "share"
    return root / "Codex" / "lark-ttoc-video-intake" / "logs"


def parse_date(value: str) -> date:
    now = datetime.now(TIMEZONE).date()
    if value.casefold() in {"today", "今天", "今日"}:
        return now
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    parts = value.replace("/", ".").split(".")
    if len(parts) == 2 and all(item.isdigit() for item in parts):
        return date(now.year, int(parts[0]), int(parts[1]))
    raise ValueError(f"无法识别日期：{value}")


def date_range(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def read_reports(log_dir: Path, start: date, end: date) -> list[dict[str, Any]]:
    reports: dict[str, dict[str, Any]] = {}
    start_iso = start.isoformat()
    end_iso = end.isoformat()
    for current in date_range(start, end):
        day_dir = log_dir / current.isoformat()
        if not day_dir.is_dir():
            continue
        for path in sorted(day_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict) or not payload.get("run_id"):
                continue
            if payload.get("date") != current.isoformat():
                continue
            reports[str(payload["run_id"])] = payload
    ranges_dir = log_dir / "ranges"
    if ranges_dir.is_dir():
        for path in sorted(ranges_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict) or not payload.get("run_id"):
                continue
            dates = payload.get("dates")
            if not isinstance(dates, list) or not any(start_iso <= str(d) <= end_iso for d in dates):
                continue
            reports[str(payload["run_id"])] = payload
    return sorted(reports.values(), key=lambda item: (str(item.get("date")), str(item.get("started_at"))))


def uploaded_rows(report: dict[str, Any], start_iso: str | None = None, end_iso: str | None = None) -> list[dict[str, Any]]:
    files = report.get("files")
    if not isinstance(files, list):
        return []
    rows = [item for item in files if isinstance(item, dict) and item.get("result") == "uploaded_now"]
    if start_iso and end_iso and report.get("dates"):
        rows = [
            item
            for item in rows
            if start_iso <= str(item.get("folder_date") or "") <= end_iso
        ]
    return rows


def customer_key(row: dict[str, Any]) -> str:
    return str(
        row.get("contract_no")
        or row.get("customer_name")
        or row.get("customer_folder")
        or "unknown"
    )


def round_or_zero(value: float, digits: int = 3) -> float:
    return round(value, digits) if value else 0


def build_report(reports: list[dict[str, Any]], start: date, end: date, log_dir: Path) -> dict[str, Any]:
    days = (end - start).days + 1
    start_iso = start.isoformat()
    end_iso = end.isoformat()
    effective = [
        (report, rows)
        for report in reports
        if (rows := uploaded_rows(report, start_iso, end_iso))
    ]
    all_uploaded = [row for _, rows in effective for row in rows]
    total_videos = len(all_uploaded)
    total_bytes = sum(int(row.get("size_bytes") or 0) for row in all_uploaded)
    upload_duration = sum(float(report.get("duration_seconds") or 0) for report, _ in effective)
    all_duration = sum(float(report.get("duration_seconds") or 0) for report in reports)
    unique_customers = sorted({customer_key(row) for row in all_uploaded})
    customer_batches = sum(len({customer_key(row) for row in rows}) for _, rows in effective)

    daily: list[dict[str, Any]] = []
    for current in date_range(start, end):
        day_iso = current.isoformat()
        current_effective: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        for report, batch_rows in effective:
            if report.get("dates"):
                matched = [row for row in batch_rows if str(row.get("folder_date") or "") == day_iso]
                if matched:
                    current_effective.append((report, matched))
            elif report.get("date") == day_iso:
                current_effective.append((report, batch_rows))
        rows = [row for _, batch_rows in current_effective for row in batch_rows]
        daily.append(
            {
                "date": day_iso,
                "upload_batches": len(current_effective),
                "customers": len({customer_key(row) for row in rows}),
                "videos": len(rows),
                "bytes": sum(int(row.get("size_bytes") or 0) for row in rows),
                "duration_seconds": round_or_zero(
                    sum(float(report.get("duration_seconds") or 0) for report, _ in current_effective)
                ),
            }
        )

    operation_counts: Counter[str] = Counter()
    telemetry = {
        "instrumented_runs": 0,
        "lark_cli_calls": 0,
        "lark_cli_failures": 0,
        "automatic_retries": 0,
        "lark_cli_duration_seconds": 0.0,
    }
    for report in reports:
        lark = ((report.get("metrics") or {}).get("lark") or {})
        if "calls" not in lark:
            continue
        telemetry["instrumented_runs"] += 1
        telemetry["lark_cli_calls"] += int(lark.get("calls") or 0)
        telemetry["lark_cli_failures"] += int(lark.get("failures") or 0)
        telemetry["automatic_retries"] += int(lark.get("automatic_retries") or 0)
        telemetry["lark_cli_duration_seconds"] += float(lark.get("duration_seconds") or 0)
        operation_counts.update(
            {str(key): int(value) for key, value in (lark.get("operations") or {}).items()}
        )
    telemetry["lark_cli_duration_seconds"] = round_or_zero(
        float(telemetry["lark_cli_duration_seconds"])
    )
    telemetry["operations"] = dict(sorted(operation_counts.items()))
    telemetry["coverage_note"] = (
        "接口调用统计只覆盖升级后生成、且含 metrics 的日志；历史日志仍计入视频、流量和时长。"
    )

    upload_mode = [report for report in reports if report.get("mode") == "upload"]
    preview_mode = [report for report in reports if report.get("mode") == "preview"]
    return {
        "ok": True,
        "period": {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "calendar_days": days,
        },
        "runs": {
            "all": len(reports),
            "upload_mode": len(upload_mode),
            "preview_mode": len(preview_mode),
            "effective_upload_batches": len(effective),
            "failed": sum(1 for report in reports if report.get("ok") is False),
            "empty_upload_scans": sum(
                1
                for report in upload_mode
                if report.get("ok") is True and not uploaded_rows(report)
            ),
            "all_duration_seconds": round_or_zero(all_duration),
            "effective_upload_duration_seconds": round_or_zero(upload_duration),
        },
        "uploads": {
            "videos": total_videos,
            "bytes": total_bytes,
            "gigabytes_decimal": round_or_zero(total_bytes / 1_000_000_000),
            "gibibytes": round_or_zero(total_bytes / (1024**3)),
            "customer_batches": customer_batches,
            "unique_customers": len(unique_customers),
            "customer_keys": unique_customers,
        },
        "averages": {
            "videos_per_calendar_day": round_or_zero(total_videos / days),
            "bytes_per_calendar_day": round_or_zero(total_bytes / days),
            "bytes_per_video": round_or_zero(total_bytes / total_videos) if total_videos else 0,
            "seconds_per_video": round_or_zero(upload_duration / total_videos) if total_videos else 0,
            "seconds_per_effective_batch": (
                round_or_zero(upload_duration / len(effective)) if effective else 0
            ),
            "customer_batches_per_calendar_day": round_or_zero(customer_batches / days),
        },
        "telemetry": telemetry,
        "daily": daily,
        "log_dir": str(log_dir),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", "--from-date", dest="from_date", default="today")
    parser.add_argument("--to", "--to-date", dest="to_date", default="today")
    parser.add_argument("--log-dir", help="Override the default local log directory")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        start = parse_date(args.from_date)
        end = parse_date(args.to_date)
        if end < start:
            raise ValueError("结束日期不能早于开始日期。")
        log_dir = Path(args.log_dir).expanduser().resolve() if args.log_dir else default_log_dir()
        reports = read_reports(log_dir, start, end)
        print(json.dumps(build_report(reports, start, end, log_dir), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False, indent=2))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
