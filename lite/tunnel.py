"""Shared phone/desktop entry. Public traffic always goes through the Lite gate."""
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import time
from urllib.parse import urlencode
import urllib.request

GATE = "http://127.0.0.1:8191"
CF = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
NGROK = "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz"
CF_URL = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com\b")
NG_URL = re.compile(r"https://[a-z0-9.-]+\.(?:ngrok-free\.app|ngrok-free\.dev|ngrok\.io|ngrok\.app)\b")


def healthy(url):
    if url != GATE and not (CF_URL.fullmatch(url) or NG_URL.fullmatch(url)):
        return False
    req = urllib.request.Request(url + "/__health", headers={"ngrok-skip-browser-warning": "1"})
    try:
        with urllib.request.urlopen(req, timeout=4) as response:
            return response.status == 200 and response.read(16) == b"ok"
    except OSError:
        return False


def ngrok_token():
    try:
        from google.colab import userdata
        return (userdata.get("NGROK_AUTHTOKEN") or "").strip()
    except Exception:
        return os.environ.get("NGROK_AUTHTOKEN", "").strip()


def binary(local, name):
    target = local / name
    if target.is_file() and target.stat().st_size:
        return target
    with tempfile.TemporaryDirectory(dir=local) as tmp:
        download = Path(tmp) / "download"
        src = CF if name == "cloudflared" else NGROK
        subprocess.run(["wget", "-q", "-O", str(download), src], timeout=90, check=True)
        if name == "ngrok":
            with tarfile.open(download, "r:gz") as archive:
                member = archive.getmember("ngrok")
                if not member.isfile():
                    raise ValueError("ngrok archive")
                download = download.with_suffix(".bin")
                with archive.extractfile(member) as stream, download.open("wb") as out:
                    shutil.copyfileobj(stream, out)
        download.chmod(0o755)
        download.replace(target)
    return target


def attempt(local, stop, token=None):
    name = "ngrok" if token else "cloudflared"
    exe = binary(local, name)
    env = os.environ.copy()
    if token:
        env["NGROK_AUTHTOKEN"] = token
        args = ["http", "127.0.0.1:8191", "--inspect=false", "--log", "stdout", "--log-format", "logfmt"]
    else:
        args = ["tunnel", "--no-autoupdate", "--url", GATE]
    log = local / (name + "-new.log")
    with log.open("w") as out:
        proc = subprocess.Popen([str(exe), *args], stdout=out, stderr=subprocess.STDOUT, env=env)
    ready = False
    try:
        deadline = time.monotonic() + (45 if token else 90)
        pattern = NG_URL if token else CF_URL
        while proc.poll() is None and time.monotonic() < deadline:
            text = log.read_text(errors="replace")
            match = pattern.search(text)
            if match and healthy(match[0]) and proc.poll() is None:
                ready = True
                return proc, match[0]
            if not token and re.search(r"\b429\b|Too Many Requests", text):
                break
            time.sleep(1)
        text = log.read_text(errors="replace")
        if not token and re.search(r"\b429\b|Too Many Requests", text):
            raise RuntimeError("429")
        error = re.search(r"ERR_NGROK_\d+", text)
        reason = "已分配网址，但门禁健康检查未通过" if pattern.search(text) else "没有分配网址"
        raise RuntimeError(error[0] if error else reason)
    finally:
        if not ready:
            stop(proc)


def new_tunnel(local, stop):
    for delay in (5, 12, 0):
        try:
            return attempt(local, stop)
        except RuntimeError as exc:
            if str(exc) == "429" and delay:
                print(f"Cloudflare 限流 429，{delay} 秒后重试。", flush=True)
                time.sleep(delay)
                continue
            print("Cloudflare 失败：", exc)
            break
        except (OSError, subprocess.SubprocessError) as exc:
            print("Cloudflare 下载或启动失败：", type(exc).__name__)
            break
    token = ngrok_token()
    if not token:
        print("如需备用线路，请在 Colab 密钥中添加 NGROK_AUTHTOKEN 并授权当前笔记本。")
        return None
    print("正在改用 ngrok 备用线路…", flush=True)
    try:
        return attempt(local, stop, token)
    except RuntimeError as exc:
        print("ngrok 失败：", exc)
    except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.SubprocessError) as exc:
        print("ngrok 下载或启动失败：", type(exc).__name__)
    return None


def show_qr(login_url):
    try:
        import sys
        from IPython.display import display
        try:
            import qrcode
        except ImportError:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                            "qrcode==8.2"], check=True, timeout=45, capture_output=True)
            import qrcode
        code = qrcode.QRCode(box_size=5, border=4)
        code.add_data(login_url)
        display(code.make_image(fill_color="black", back_color="white").get_image())
    except Exception:
        print("二维码生成失败，请复制上方完整链接。")


def connect(state, root, local, alive, stop, spawn, force=False):
    if not alive(state.get("toybox")):
        raise RuntimeError("请先运行③。")
    if not (alive(state.get("gate")) and state.get("password") and healthy(GATE)):
        stop(state.get("gate"))
        state["password"] = secrets.token_urlsafe(12)
        spawn(state, "gate", [str(root / "authproxy.py")], root,
              GATE + "/__health", H3_GATE_TOKEN=state["password"])
    if not healthy(GATE):
        print("本机口令门禁 8191 未就绪，已停止申请公网网址。")
        return False
    old, url = state.get("tunnel"), state.get("url") or ""
    usable = alive(old) and healthy(url)
    if force or not usable:
        print("正在申请手机和电脑共用的网址…", flush=True)
        result = new_tunnel(local, stop)
        if result:
            proc, url = result
            state.update(tunnel=proc, url=url)
            stop(old)
        elif usable and alive(old) and healthy(url):
            print("换址失败，保留原网址。")
        else:
            print("公网入口未就绪。服务仍在运行，稍后可重跑③重试。")
            return False
    else:
        print("已复用在线隧道。")
    # Gate exchanges k for an HttpOnly cookie and redirects to a clean URL.
    login_url = url + "/?" + urlencode({"k": state["password"]})
    print("📱 手机 / 电脑一键登录（请复制下面的完整链接）")
    print(login_url)
    show_qr(login_url)
    if NG_URL.fullmatch(url):
        print("如出现 ngrok 提示，请点击 Visit Site。")
    print("二维码和完整链接可直接访问你的工作区，请勿转发或截图。分享笔记本前请清除输出。")
    return True
