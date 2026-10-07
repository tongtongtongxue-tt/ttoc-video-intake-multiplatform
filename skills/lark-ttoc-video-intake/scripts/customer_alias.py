#!/usr/bin/env python3
"""Add a private local alias to an already cached customer mapping."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def config_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    parent = Path(local) if local else Path.home() / ".local" / "share"
    return parent / "Codex" / "lark-ttoc-video-intake" / "config.json"


def normalize(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def atomic_write(path: Path, payload: dict[str, Any]) -> None:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, help="Existing key, contract, customer name, or alias")
    parser.add_argument("--alias", required=True, help="New private alias")
    parser.add_argument("--config", help="Override runtime config path")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    path = Path(args.config).expanduser().resolve() if args.config else config_path()
    alias = args.alias.strip()
    if not alias:
        print(json.dumps({"ok": False, "error": "alias_empty"}, ensure_ascii=False))
        return 2
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(json.dumps({"ok": False, "error": "config_unreadable", "detail": str(error)}, ensure_ascii=False))
        return 2
    customers = payload.get("customers")
    if not isinstance(customers, dict):
        print(json.dumps({"ok": False, "error": "customers_invalid"}, ensure_ascii=False))
        return 2

    target_key = normalize(args.target)
    matches: list[tuple[str, dict[str, Any]]] = []
    alias_owner: str | None = None
    for key, mapping in customers.items():
        if not isinstance(mapping, dict):
            continue
        values = [key, mapping.get("contract_no"), mapping.get("customer_name"), *mapping.get("aliases", [])]
        if any(normalize(value) == target_key for value in values):
            matches.append((key, mapping))
        if any(normalize(value) == normalize(alias) for value in values):
            alias_owner = key
    if len(matches) != 1:
        print(
            json.dumps(
                {"ok": False, "error": "target_not_unique", "candidate_count": len(matches)},
                ensure_ascii=False,
            )
        )
        return 2

    key, mapping = matches[0]
    if alias_owner is not None and alias_owner != key:
        print(json.dumps({"ok": False, "error": "alias_already_used"}, ensure_ascii=False))
        return 2
    aliases = [str(item) for item in mapping.get("aliases", []) if str(item).strip()]
    changed = not any(normalize(item) == normalize(alias) for item in aliases)
    if changed:
        aliases.append(alias)
        mapping["aliases"] = aliases
        customers[key] = mapping
        if not args.dry_run:
            atomic_write(path, payload)
    print(
        json.dumps(
            {"ok": True, "alias": alias, "changed": changed, "dry_run": args.dry_run},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
