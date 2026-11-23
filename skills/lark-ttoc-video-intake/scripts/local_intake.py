#!/usr/bin/env python3
"""Resolve local TTOC video folders and maintain an idempotency ledger."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


VIDEO_EXTENSIONS = {".mp4", ".mov"}
MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024
STATUSES = {"planned", "record_created", "uploaded"}


def emit(payload: dict[str, Any], exit_code: int = 0) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    raise SystemExit(exit_code)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_ledger_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        root = Path(local)
    else:
        root = Path.home() / ".local" / "share"
    return root / "Codex" / "lark-ttoc-video-intake" / "upload-ledger.sqlite3"


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[\s_（）()【】\[\]{}]+", "", value)


def natural_key(value: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", value)]


def date_parts(value: str) -> tuple[int | None, int, int] | None:
    normalized = unicodedata.normalize("NFKC", value)
    compact = re.sub(r"\D", "", normalized)
    if len(compact) == 8 and compact.startswith(("19", "20")):
        return int(compact[:4]), int(compact[4:6]), int(compact[6:8])

    groups = [int(item) for item in re.findall(r"\d+", normalized)]
    if len(groups) >= 3 and groups[-3] >= 1900:
        return groups[-3], groups[-2], groups[-1]
    if len(groups) >= 2:
        return None, groups[-2], groups[-1]
    return None


def date_matches(folder_name: str, requested: str) -> bool:
    if "素材" in folder_name or not re.fullmatch(r"[\d\s.\-_/年月日]+", folder_name):
        return False
    expected = date_parts(requested)
    actual = date_parts(folder_name)
    if not expected or not actual:
        return normalize_text(requested) in normalize_text(folder_name)
    expected_year, expected_month, expected_day = expected
    actual_year, actual_month, actual_day = actual
    if (expected_month, expected_day) != (actual_month, actual_day):
        return False
    if expected_year is not None and actual_year is not None:
        return expected_year == actual_year
    return True


def visible_directories(root: Path) -> list[Path]:
    try:
        return [item for item in root.iterdir() if item.is_dir() and not item.name.startswith(".")]
    except OSError:
        return []


def discover_folder(
    roots: Iterable[Path], contract: str, customer: str | None, date: str
) -> tuple[list[Path], str]:
    root_list: list[Path] = []
    seen_roots: set[str] = set()
    for root in roots:
        try:
            resolved = root.resolve(strict=True)
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen_roots:
            seen_roots.add(key)
            root_list.append(resolved)

    contract_key = normalize_text(contract)
    customer_key = normalize_text(customer or "")
    contract_clients: list[Path] = []
    customer_clients: list[Path] = []

    for root in root_list:
        for candidate in [root, *visible_directories(root)]:
            name_key = normalize_text(candidate.name)
            if contract_key and contract_key in name_key:
                contract_clients.append(candidate)
            elif customer_key and customer_key in name_key:
                customer_clients.append(candidate)

    def collect_date_matches(client_dirs: Iterable[Path]) -> list[Path]:
        matches: list[Path] = []
        seen: set[str] = set()
        for client in client_dirs:
            for child in visible_directories(client):
                if not date_matches(child.name, date):
                    continue
                key = os.path.normcase(str(child.resolve()))
                if key not in seen:
                    seen.add(key)
                    matches.append(child.resolve())
        return sorted(matches, key=lambda path: natural_key(str(path)))

    contract_matches = collect_date_matches(contract_clients)
    if contract_matches:
        return contract_matches, "contract"
    return collect_date_matches(customer_clients), "customer"


def is_hidden(path: Path) -> bool:
    if path.name.startswith("."):
        return True
    try:
        attributes = getattr(path.stat(), "st_file_attributes", 0)
    except OSError:
        return False
    hidden_flag = getattr(__import__("stat"), "FILE_ATTRIBUTE_HIDDEN", 0)
    return bool(hidden_flag and attributes & hidden_flag)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_path_key(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


def connect_ledger(path: Path, create: bool) -> sqlite3.Connection | None:
    if not path.exists() and not create:
        return None
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=30)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS uploads (
                base_token TEXT NOT NULL,
                table_id TEXT NOT NULL,
                contract_no TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                file_name TEXT NOT NULL,
                source_path TEXT NOT NULL,
                customer_record_id TEXT,
                record_id TEXT,
                video_number TEXT,
                status TEXT NOT NULL CHECK(status IN ('planned','record_created','uploaded')),
                created_at_utc TEXT NOT NULL,
                updated_at_utc TEXT NOT NULL,
                PRIMARY KEY (base_token, table_id, contract_no, sha256)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS fingerprints (
                path_key TEXT PRIMARY KEY,
                size_bytes INTEGER NOT NULL,
                mtime_ns INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                updated_at_utc TEXT NOT NULL
            )
            """
        )
        connection.commit()
        return connection

    uri = path.resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=30)


def ledger_lookup(
    connection: sqlite3.Connection | None,
    base_token: str,
    table_id: str,
    contract: str,
    fingerprint: str,
) -> dict[str, Any] | None:
    if connection is None:
        return None
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(
            """
            SELECT status, record_id, video_number, source_path, file_name, size_bytes,
                   customer_record_id, updated_at_utc
            FROM uploads
            WHERE base_token = ? AND table_id = ? AND contract_no = ? AND sha256 = ?
            """,
            (base_token, table_id, contract, fingerprint),
        ).fetchone()
    except sqlite3.DatabaseError:
        return None
    return dict(row) if row else None


def fingerprint_cache_lookup(
    connection: sqlite3.Connection,
    path: Path,
    size_bytes: int,
    mtime_ns: int,
) -> str | None:
    try:
        row = connection.execute(
            """
            SELECT sha256
            FROM fingerprints
            WHERE path_key = ? AND size_bytes = ? AND mtime_ns = ?
            """,
            (normalized_path_key(path), size_bytes, mtime_ns),
        ).fetchone()
    except sqlite3.DatabaseError:
        return None
    return str(row[0]) if row else None


def fingerprint_cache_upsert(
    connection: sqlite3.Connection,
    path: Path,
    size_bytes: int,
    mtime_ns: int,
    fingerprint: str,
) -> None:
    connection.execute(
        """
        INSERT INTO fingerprints (path_key, size_bytes, mtime_ns, sha256, updated_at_utc)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(path_key) DO UPDATE SET
            size_bytes = excluded.size_bytes,
            mtime_ns = excluded.mtime_ns,
            sha256 = excluded.sha256,
            updated_at_utc = excluded.updated_at_utc
        """,
        (normalized_path_key(path), size_bytes, mtime_ns, fingerprint, now_utc()),
    )
    connection.commit()


def resolve_scan_folder(args: argparse.Namespace) -> tuple[Path, dict[str, Any]]:
    if args.folder:
        folder = Path(args.folder).expanduser()
        try:
            folder = folder.resolve(strict=True)
        except OSError as error:
            emit({"ok": False, "error": "folder_not_found", "message": str(error)}, 2)
        if not folder.is_dir():
            emit({"ok": False, "error": "not_a_directory", "folder": str(folder)}, 2)
        return folder, {"selection": "explicit_folder"}

    if not args.root or not args.date:
        emit(
            {
                "ok": False,
                "error": "missing_folder_selector",
                "message": "Use --folder, or provide --root and --date.",
            },
            2,
        )
    candidates, mode = discover_folder(
        [Path(item).expanduser() for item in args.root], args.contract, args.customer, args.date
    )
    if len(candidates) != 1:
        emit(
            {
                "ok": False,
                "error": "folder_not_found" if not candidates else "ambiguous_folder",
                "match_mode": mode,
                "candidates": [str(item) for item in candidates],
            },
            2,
        )
    return candidates[0], {"selection": "discovered", "match_mode": mode}


def scan_command(args: argparse.Namespace) -> None:
    folder, selection = resolve_scan_folder(args)
    files = [
        item
        for item in folder.iterdir()
        if item.is_file()
        and item.suffix.casefold() in VIDEO_EXTENSIONS
        and not is_hidden(item)
        and not item.name.startswith("~$")
    ]
    files.sort(key=lambda item: natural_key(item.name))
    if not files:
        emit({"ok": False, "error": "no_videos", "folder": str(folder), **selection}, 2)

    initial: dict[Path, tuple[int, int]] = {}
    for path in files:
        stat_result = path.stat()
        initial[path] = (stat_result.st_size, stat_result.st_mtime_ns)
    if args.stability_seconds > 0:
        time.sleep(args.stability_seconds)

    ledger_path = Path(args.ledger).expanduser().resolve() if args.ledger else default_ledger_path()
    ledger = connect_ledger(ledger_path, create=True)
    assert ledger is not None
    results: list[dict[str, Any]] = []
    has_failure = False

    try:
        for path in files:
            result: dict[str, Any] = {
                "name": path.name,
                "path": str(path.resolve()),
                "extension": path.suffix.casefold(),
            }
            try:
                current = path.stat()
                result["size_bytes"] = current.st_size
                result["mtime_ns"] = current.st_mtime_ns
                result["mtime_utc"] = datetime.fromtimestamp(
                    current.st_mtime, timezone.utc
                ).isoformat(timespec="seconds")
                result["stable"] = initial[path] == (current.st_size, current.st_mtime_ns)
                result["under_2gb"] = current.st_size <= MAX_FILE_SIZE
                if not result["stable"]:
                    result["state"] = "unstable"
                    has_failure = True
                elif not result["under_2gb"]:
                    result["state"] = "too_large"
                    has_failure = True
                else:
                    fingerprint = None
                    if not args.no_hash_cache:
                        fingerprint = fingerprint_cache_lookup(
                            ledger, path, current.st_size, current.st_mtime_ns
                        )
                    if fingerprint:
                        result["hash_source"] = "cache"
                    else:
                        fingerprint = sha256_file(path)
                        after_hash = path.stat()
                        if (after_hash.st_size, after_hash.st_mtime_ns) != (current.st_size, current.st_mtime_ns):
                            result.update(state="unstable", stable=False)
                            has_failure = True
                            results.append(result)
                            continue
                        result["hash_source"] = "computed"
                        if not args.no_hash_cache:
                            fingerprint_cache_upsert(
                                ledger,
                                path,
                                current.st_size,
                                current.st_mtime_ns,
                                fingerprint,
                            )
                    result["sha256"] = fingerprint
                    existing = ledger_lookup(
                        ledger, args.base_token, args.table_id, args.contract, fingerprint
                    )
                    if existing:
                        result["state"] = existing["status"]
                        result["ledger"] = existing
                    else:
                        result["state"] = "new"
            except (OSError, PermissionError) as error:
                result["state"] = "unreadable"
                result["message"] = str(error)
                has_failure = True
            results.append(result)
    finally:
        if ledger is not None:
            ledger.close()

    emit(
        {
            "ok": not has_failure,
            "folder": str(folder),
            "contract": args.contract,
            "customer_hint": args.customer,
            "date_hint": args.date,
            "ledger_path": str(ledger_path),
            "video_count": len(results),
            "files": results,
            **selection,
        },
        0 if not has_failure else 3,
    )


def validate_fingerprint(value: str) -> str:
    normalized = value.casefold()
    if not re.fullmatch(r"[0-9a-f]{64}", normalized):
        emit({"ok": False, "error": "invalid_sha256"}, 2)
    return normalized


def common_ledger_key(args: argparse.Namespace) -> tuple[str, str, str, str]:
    return args.base_token, args.table_id, args.contract, validate_fingerprint(args.sha256)


def reserve_command(args: argparse.Namespace) -> None:
    ledger_path = Path(args.ledger).expanduser().resolve() if args.ledger else default_ledger_path()
    connection = connect_ledger(ledger_path, create=True)
    assert connection is not None
    key = common_ledger_key(args)
    timestamp = now_utc()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = ledger_lookup(connection, *key)
        if existing:
            connection.rollback()
            emit(
                {
                    "ok": False,
                    "error": "fingerprint_already_reserved",
                    "status": existing["status"],
                    "record_id": existing["record_id"],
                    "video_number": existing["video_number"],
                },
                4,
            )
        connection.execute(
            """
            INSERT INTO uploads (
                base_token, table_id, contract_no, sha256, size_bytes, file_name,
                source_path, status, created_at_utc, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?)
            """,
            (*key, args.size_bytes, args.file_name, str(Path(args.source_path).resolve()), timestamp, timestamp),
        )
        connection.commit()
    finally:
        connection.close()
    emit({"ok": True, "status": "planned", "ledger_path": str(ledger_path)})


def mark_created_command(args: argparse.Namespace) -> None:
    ledger_path = Path(args.ledger).expanduser().resolve() if args.ledger else default_ledger_path()
    if not ledger_path.exists():
        emit({"ok": False, "error": "ledger_not_found"}, 4)
    connection = connect_ledger(ledger_path, create=True)
    assert connection is not None
    key = common_ledger_key(args)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = ledger_lookup(connection, *key)
        if not existing:
            connection.rollback()
            emit({"ok": False, "error": "planned_entry_not_found"}, 4)
        if existing["status"] == "uploaded":
            connection.rollback()
            emit({"ok": False, "error": "already_uploaded", **existing}, 4)
        if existing["status"] == "record_created" and existing["record_id"] != args.record_id:
            connection.rollback()
            emit({"ok": False, "error": "record_id_conflict", **existing}, 4)
        connection.execute(
            """
            UPDATE uploads
            SET status = 'record_created', customer_record_id = ?, record_id = ?, updated_at_utc = ?
            WHERE base_token = ? AND table_id = ? AND contract_no = ? AND sha256 = ?
            """,
            (args.customer_record_id, args.record_id, now_utc(), *key),
        )
        connection.commit()
    finally:
        connection.close()
    emit({"ok": True, "status": "record_created", "record_id": args.record_id})


def mark_uploaded_command(args: argparse.Namespace) -> None:
    ledger_path = Path(args.ledger).expanduser().resolve() if args.ledger else default_ledger_path()
    if not ledger_path.exists():
        emit({"ok": False, "error": "ledger_not_found"}, 4)
    connection = connect_ledger(ledger_path, create=True)
    assert connection is not None
    key = common_ledger_key(args)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = ledger_lookup(connection, *key)
        if not existing:
            connection.rollback()
            emit({"ok": False, "error": "created_entry_not_found"}, 4)
        if existing["record_id"] != args.record_id:
            connection.rollback()
            emit({"ok": False, "error": "record_id_conflict", **existing}, 4)
        connection.execute(
            """
            UPDATE uploads
            SET status = 'uploaded', video_number = ?, updated_at_utc = ?
            WHERE base_token = ? AND table_id = ? AND contract_no = ? AND sha256 = ?
            """,
            (args.video_number, now_utc(), *key),
        )
        connection.commit()
    finally:
        connection.close()
    emit(
        {
            "ok": True,
            "status": "uploaded",
            "record_id": args.record_id,
            "video_number": args.video_number,
        }
    )


def release_planned_command(args: argparse.Namespace) -> None:
    ledger_path = Path(args.ledger).expanduser().resolve() if args.ledger else default_ledger_path()
    if not ledger_path.exists():
        emit({"ok": False, "error": "ledger_not_found"}, 4)
    connection = connect_ledger(ledger_path, create=True)
    assert connection is not None
    key = common_ledger_key(args)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = ledger_lookup(connection, *key)
        if not existing:
            connection.rollback()
            emit({"ok": False, "error": "planned_entry_not_found"}, 4)
        if existing["status"] != "planned" or existing["record_id"]:
            connection.rollback()
            emit({"ok": False, "error": "cannot_release_non_planned", **existing}, 4)
        connection.execute(
            "DELETE FROM uploads WHERE base_token = ? AND table_id = ? AND contract_no = ? AND sha256 = ?",
            key,
        )
        connection.commit()
    finally:
        connection.close()
    emit({"ok": True, "status": "released"})


def add_common_target_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--base-token", required=True)
    parser.add_argument("--table-id", required=True)
    parser.add_argument("--contract", required=True)
    parser.add_argument("--ledger")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser("scan", help="Resolve a folder, hash videos, and check the ledger")
    add_common_target_flags(scan)
    scan.add_argument("--folder")
    scan.add_argument("--root", action="append")
    scan.add_argument("--customer")
    scan.add_argument("--date")
    scan.add_argument("--stability-seconds", type=float, default=2.0)
    scan.add_argument("--no-hash-cache", action="store_true")
    scan.set_defaults(func=scan_command)

    reserve = subparsers.add_parser("reserve", help="Reserve a new fingerprint before Base creation")
    add_common_target_flags(reserve)
    reserve.add_argument("--sha256", required=True)
    reserve.add_argument("--size-bytes", type=int, required=True)
    reserve.add_argument("--file-name", required=True)
    reserve.add_argument("--source-path", required=True)
    reserve.set_defaults(func=reserve_command)

    created = subparsers.add_parser("mark-created", help="Attach the created Base record ID")
    add_common_target_flags(created)
    created.add_argument("--sha256", required=True)
    created.add_argument("--customer-record-id", required=True)
    created.add_argument("--record-id", required=True)
    created.set_defaults(func=mark_created_command)

    uploaded = subparsers.add_parser("mark-uploaded", help="Mark a verified upload complete")
    add_common_target_flags(uploaded)
    uploaded.add_argument("--sha256", required=True)
    uploaded.add_argument("--record-id", required=True)
    uploaded.add_argument("--video-number", required=True)
    uploaded.set_defaults(func=mark_uploaded_command)

    release = subparsers.add_parser(
        "release-planned", help="Release a reservation only after a definite create failure"
    )
    add_common_target_flags(release)
    release.add_argument("--sha256", required=True)
    release.set_defaults(func=release_planned_command)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        emit({"ok": False, "error": "interrupted"}, 130)
    except Exception as error:  # Keep machine-readable failures at the script boundary.
        emit({"ok": False, "error": "unexpected_error", "message": str(error)}, 1)


if __name__ == "__main__":
    main()
