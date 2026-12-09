"""Bounded spelling suggestions and content-bound batch review; no API writes."""
import hashlib
import json

# Conservative confusion dictionary, not a universal Chinese pronunciation engine.
# Personal extensions belong in config.name_review_groups, never in shared customer data.
GROUPS = ("腾滕", "晓小", "萍平", "慧惠", "军君", "伟玮", "佳嘉", "杨扬", "义毅")


def name_variants(name, extra_groups=()):
    groups = list(GROUPS) + list(extra_groups)
    if any(not isinstance(g, str) or not 2 <= len(g) <= 10 for g in groups):
        raise ValueError("name_review_groups 必须是每项 2–10 字的同音字组。")
    result = []
    for i, char in enumerate(name):
        for group in groups:
            if char in group:
                for replacement in group:
                    candidate = name[:i] + replacement + name[i+1:]
                    if candidate != name and candidate not in result:
                        result.append(candidate)
    return result[:6]


def review_batch(report, config):
    """Bind approval to all scanned files and destination, not just counts."""
    policy = config.get("review_policy", {})
    if not isinstance(policy, dict):
        raise ValueError("review_policy 必须为对象。")
    limits = {"max_new_files": policy.get("max_new_files", 30),
              "max_file_bytes": policy.get("max_file_bytes"),
              "max_batch_bytes": policy.get("max_batch_bytes")}
    for key, value in limits.items():
        if value is not None and (type(value) is not int or value <= 0):
            raise ValueError(key + " 必须为正整数或 null。")
    rows = report.get("files", [])
    pending = [r for r in rows if r.get("state") != "uploaded"]
    warnings = []
    if limits["max_new_files"] and len(pending) > limits["max_new_files"]:
        warnings.append({"type": "unusual_count", "count": len(pending), "limit": limits["max_new_files"]})
    total = sum(int(r.get("size_bytes") or 0) for r in pending)
    if limits["max_batch_bytes"] and total > limits["max_batch_bytes"]:
        warnings.append({"type": "unusual_batch_size", "bytes": total, "limit": limits["max_batch_bytes"]})
    for row in pending:
        if limits["max_file_bytes"] and row["size_bytes"] > limits["max_file_bytes"]:
            warnings.append({"type": "unusual_file_size", "file": row["file_name"],
                             "customer": row.get("customer_name"), "bytes": row["size_bytes"]})
    manifest = [{k: r.get(k) for k in ("path", "file_path", "folder", "folder_date", "file_name", "sha256",
                "size_bytes", "mtime_ns", "customer_record_id", "contract_no")} for r in rows]
    manifest.sort(key=lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False))
    binding = {"date": report["date"], "root": report["root"], "base": config["base"],
               "align_folder_date": bool(report.get("align_folder_date")), "policy": limits, "files": manifest}
    token = hashlib.sha256(json.dumps(binding, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"token": token, "warnings": warnings, "pending_count": len(pending),
            "pending_bytes": total, "required": bool(warnings)}
