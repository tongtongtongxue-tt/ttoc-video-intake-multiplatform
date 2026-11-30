"""Explicit intake permission profile; URL acquisition and QR rendering are separate."""
import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_intake as batch

SCOPES = (
    "base:app:read", "base:block:read", "base:field:read", "base:record:read",
    "base:record:create", "base:record:update", "docs:document.media:upload",
)


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)


def qrcode(cli, url):
    # URL is opaque: never rewrite it. No device code is persisted.
    try:
        folder = batch.runtime_root() / "auth"
        folder.mkdir(parents=True, exist_ok=True)
        name = "qrcode-" + uuid.uuid4().hex[:8] + ".png"
        result = subprocess.run(
            [cli.executable, "auth", "qrcode", url, "--output", "./" + name],
            cwd=folder, capture_output=True, env=cli.environment, timeout=15)
        path = folder / name
        if result.returncode != 0 or not path.is_file():
            raise OSError("QR generation failed")
        return {"ok": True, "status": "qrcode_ready", "verification_url": url,
                "qrcode_path": str(path)}
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "status": "qrcode_unavailable", "verification_url": url,
                "message": "二维码未生成；请直接打开上方授权链接。不需要重置 Secret。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--start", action="store_true")
    action.add_argument("--complete", metavar="DEVICE_CODE")
    action.add_argument("--qrcode", metavar="VERIFICATION_URL")
    parser.add_argument("--cli")
    parser.add_argument("--reauthorize", action="store_true",
                        help="Use with --start only after confirming first login or invalid user authorization.")
    args = parser.parse_args()
    if not args.start and not args.complete and not args.qrcode:
        emit({"scopes": SCOPES, "excluded": ["search:docs:read"],
              "note": "必要权限仍可能受企业审批管控；资源访问权限需另外授予。"})
        return 0
    cli = batch.LarkCLI(args.cli)
    if args.qrcode:
        payload = qrcode(cli, args.qrcode)
        emit(payload)
        return 0 if payload["ok"] else 2
    requested_scopes = list(SCOPES)
    if args.reauthorize and not args.start:
        parser.error("--reauthorize requires --start")
    if args.start and not args.reauthorize:
        status = subprocess.run(
            [cli.executable, "auth", "status", "--json", "--verify"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=cli.environment, timeout=30)
        state = batch.json_from_output(status.stdout) or batch.json_from_output(status.stderr) or {}
        # A failed check is not evidence that fresh consent is needed.
        if status.returncode != 0 or state.get("ok") is False or not state.get("identities"):
            emit({"ok": False, "status": "authorization_check_failed",
                  "message": "身份检查失败或响应不完整，未发起扫码、未增加权限。请检查网络、CLI版本和应用配置；不要重置Secret。"})
            return 2
        identities = state.get("identities")
        user = identities.get("user") if isinstance(identities, dict) else None
        if not isinstance(user, dict):
            emit({"ok": False, "status": "authorization_check_failed",
                  "message": "用户身份响应格式异常，未发起授权。请核查CLI版本和profile。"})
            return 2
        granted = user.get("scope", [])
        if isinstance(granted, str):
            granted = granted.replace(",", " ").split()
        if not isinstance(granted, list) or any(not isinstance(s, str) for s in granted):
            emit({"ok": False, "status": "authorization_check_failed",
                  "message": "无法识别权限列表，未发起授权。请核查CLI响应格式。"})
            return 2
        if status.returncode == 0 and state.get("verified") is True and state.get("identity") == "user" and set(SCOPES) <= set(granted or []):
            emit({"ok": True, "status": "already_authorized", "user_name": user.get("userName"),
                  "message": "当前用户登录有效且必要权限齐全，无需再次扫码。"})
            return 0
        if state.get("verified") is True and state.get("identity") == "user":
            if "scope" not in user:
                emit({"ok": False, "status": "authorization_check_failed",
                      "message": "有效身份未返回权限列表，不能推断缺少全部权限；未发起授权。"})
                return 2
            requested_scopes = [scope for scope in SCOPES if scope not in granted]
        else:
            emit({"ok": False, "status": "identity_requires_diagnosis",
                  "message": "当前用户身份未通过验证；先核查是否登录过期、授权撤销、CLI/profile切换或网络问题。未自动发起扫码或扩大权限。"})
            return 2
    argv = ["auth", "login"]
    if args.complete:
        argv += ["--device-code", args.complete, "--json"]
    else:
        argv += ["--scope", " ".join(requested_scopes), "--no-wait", "--json"]
    result = subprocess.run([cli.executable, *argv], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", env=cli.environment, timeout=60)
    payload = batch.json_from_output(result.stdout) or batch.json_from_output(result.stderr)
    if not payload:
        emit({"ok": False, "status": "authorization_error",
              "error": "授权命令未返回有效 JSON。安装不等于授权成功；请检查 CLI 和应用配置，不要重置 Secret。"})
        return 2
    if result.returncode != 0 or payload.get("ok") is False:
        emit(payload)
        return result.returncode or 2
    if args.start:
        url = payload.get("verification_url") or payload.get("verification_uri_complete")
        if not url or not payload.get("device_code"):
            emit({"ok": False, "status": "authorization_response_invalid",
                  "error": "未取得完整授权链接和会话编号，尚未完成授权。请检查 CLI 响应，不要重绑应用。"})
            return 2
        payload["status"] = "waiting_for_authorization"
        payload["next_step"] = "先向用户显示原样授权链接；再单独执行 --qrcode <原样URL> 并展示二维码。二维码失败保留链接。结束本轮，用户确认后才执行 --complete。"
    emit(payload)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.TimeoutExpired, batch.WorkflowError) as error:
        message = error.message if isinstance(error, batch.WorkflowError) else "CLI 运行失败或超时；尚未完成授权，保留现有凭证并检查网络/环境。"
        emit({"ok": False, "status": "authorization_error", "error": message})
        raise SystemExit(2)
