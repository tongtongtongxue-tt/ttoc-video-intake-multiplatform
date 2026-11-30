"""Human-operated first-run wizard. Agent callers use auth_minimal split flow."""
import argparse
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_intake as batch
import auth_minimal


def present_authorization(cli, payload):
    """Show the URL before QR work, including when browser/image opening fails."""
    url = payload.get("verification_url") or payload.get("verification_uri_complete")
    print("需要飞书授权。请打开下面的链接；扫码和网址二选一即可：", flush=True)
    print(url, flush=True)
    print("仅授权入库所需权限，不勾选额外全域权限。", flush=True)
    try:
        if not webbrowser.open(url):
            print("未自动打开浏览器，请复制上方完整链接。", flush=True)
    except Exception:
        print("未自动打开浏览器，请复制上方完整链接。", flush=True)
    print("正在准备备用二维码（最长等待约 15 秒，链接已可使用）……", flush=True)
    qr = auth_minimal.qrcode(cli, url)
    if qr.get("ok"):
        print("二维码图片：" + qr["qrcode_path"], flush=True)
        try:
            if os.name == "nt":
                os.startfile(qr["qrcode_path"])
            else:
                webbrowser.open(Path(qr["qrcode_path"]).as_uri())
        except Exception:
            print("二维码图片未自动打开，可直接使用上方链接。", flush=True)
    else:
        print(qr["message"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--reauthorize", action="store_true",
                        help="Only for confirmed first login or invalid authorization; asks for consent.")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        print("尚未完成授权。Agent 请运行 auth_minimal.py --start，先展示链接，再运行 --qrcode 并展示图片，结束本轮等待用户确认。", flush=True)
        return 2
    cli = batch.LarkCLI(args.cli)
    extra = []
    if args.reauthorize:
        if input("仅限首次登录或已确认授权失效；网络/表权限问题不要重登。确认输入 authorize：").strip() != "authorize":
            return 2
        extra = ["--reauthorize"]
    script = Path(__file__).with_name("auth_minimal.py")
    print("正在检查必要权限并获取授权入口……", flush=True)
    completed = subprocess.run([sys.executable, "-X", "utf8", str(script), "--cli", cli.executable, "--start", *extra],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=100)
    payload = batch.json_from_output(completed.stdout)
    if completed.returncode or not payload or payload.get("ok") is False:
        print(completed.stdout or "无法取得授权入口；请检查 CLI 和应用配置。尚未完成授权。", flush=True)
        print("若确认首次登录或授权失效，可重新运行本向导并加 --reauthorize；其他错误先诊断。应用确实未配置时由 Agent 引导官方配置向导。", flush=True)
        return 2
    if payload.get("status") == "already_authorized":
        print("登录有效，无需再次扫码。当前用户：" + str(payload.get("user_name") or "姓名未返回，请在自检中核对"), flush=True)
    else:
        url = payload.get("verification_url") or payload.get("verification_uri_complete")
        code = payload.get("device_code")
        if not url or not code:
            print("未取得完整授权入口，尚未完成授权；请检查 CLI 响应，不要重绑应用。", flush=True)
            return 2
        present_authorization(cli, payload)
        if input("完成网页授权后输入 done；其他输入退出并保留当前配置：").strip() != "done":
            print("授权尚未确认，已保留配置。", flush=True)
            return 2
        finished = subprocess.run([sys.executable, "-X", "utf8", str(script), "--cli", cli.executable,
                                   "--complete", code], capture_output=True, text=True, encoding="utf-8", timeout=70)
        result = batch.json_from_output(finished.stdout) or {}
        if finished.returncode or result.get("ok") is False:
            print("授权未完成。可重新发起最小授权，无需重置 Secret。", flush=True)
            return 2
        print("授权命令已完成，正在核验身份和运营系统访问权限……", flush=True)
    return subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).with_name("self_check.py"))]).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.TimeoutExpired, batch.WorkflowError):
        print("安装向导运行失败或超时，尚未完成验证；保留现有配置，请检查网络或 CLI。", flush=True)
        raise SystemExit(2)
