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
    args = parser.parse_args()
    if not sys.stdin.isatty():
        print("尚未完成授权。Agent 请运行 auth_minimal.py --start，先展示链接，再运行 --qrcode 并展示图片，结束本轮等待用户确认。", flush=True)
        return 2
    cli = batch.LarkCLI(args.cli)
    print("正在检查本机飞书登录状态（不会重置凭证）……", flush=True)
    status = subprocess.run([cli.executable, "auth", "status", "--json", "--verify"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            env=cli.environment, timeout=30)
    state = batch.json_from_output(status.stdout) or {}
    if status.returncode != 0 or state.get("verified") is not True or state.get("identity") != "user":
        print("当前尚未验证用户登录。已有应用凭证只需授权，不要重置 Secret。", flush=True)
        answer = input("这台电脑是否尚未配置应用凭证？输入 new 打开官方配置向导，回车保留已有配置：").strip()
        if answer == "new":
            result = subprocess.run([cli.executable, "config", "init"], env=cli.environment)
            if result.returncode:
                print("应用配置未完成，尚未进入用户授权。", flush=True)
                return result.returncode
    script = Path(__file__).with_name("auth_minimal.py")
    print("正在检查必要权限并获取授权入口……", flush=True)
    completed = subprocess.run([sys.executable, "-X", "utf8", str(script), "--cli", cli.executable, "--start"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=100)
    payload = batch.json_from_output(completed.stdout)
    if completed.returncode or not payload or payload.get("ok") is False:
        print(completed.stdout or "无法取得授权入口；请检查 CLI 和应用配置。尚未完成授权。", flush=True)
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
