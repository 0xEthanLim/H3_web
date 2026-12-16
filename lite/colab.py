"""Colab runtime for H3 Toybox Lite. The notebook owns the process handles."""
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
COMFY = Path("/content/ComfyUI")
APP = Path("/content/minimax-h3-colab/toybox")
LOCAL = Path("/content/h3toybox_lite")
PH3 = ("loras/p-h3-image_lora_bf16.safetensors",
       "text_encoders/p-h3-image_text_encoder_int8_convrot.safetensors",
       "vae/p-h3-image_vae_int8_convrot.safetensors")


def alive(proc):
    return proc is not None and proc.poll() is None


def stop(proc):
    if alive(proc):
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def check_ports(state):
    for name, port in (("comfy", 8188), ("toybox", 8190), ("gate", 8191)):
        if not alive(state.get(name)):
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", port)) == 0:
                    raise RuntimeError(f"端口 {port} 已被其他服务使用。请在独立的 Colab 运行环境里启动轻量版。")


def spawn(state, name, args, cwd, url, **env):
    log = LOCAL / (name + ".log")
    with log.open("w") as out:
        proc = subprocess.Popen([sys.executable, *args], cwd=cwd, env={**os.environ, **env},
                                stdout=out, stderr=subprocess.STDOUT)
    state[name] = proc
    for _ in range(180):
        if not alive(proc):
            break
        try:
            with urllib.request.urlopen(url, timeout=3) as reply:
                if reply.status == 200:
                    return
        except OSError:
            pass
        time.sleep(2)
    stop(proc)
    print(log.read_text(errors="replace")[-3000:])
    raise RuntimeError(f"{name} 未能启动，请查看 {log}")


def launch(state, drive_enabled, save_keys):
    from google.colab import output
    if not (COMFY / "main.py").is_file() or not (APP / "server.py").is_file():
        raise RuntimeError("请先运行原版 ①②。")
    check_ports(state)
    if "h3-media-delete" in (APP / "server.py").read_text(encoding="utf-8"):
        raise RuntimeError("检测到完整版后端。请使用独立运行环境，避免混用。")
    LOCAL.mkdir(exist_ok=True)
    data = LOCAL / "data"
    if drive_enabled:
        from google.colab import drive
        drive.mount("/content/drive")
        if not Path("/content/drive/MyDrive").is_dir():
            raise RuntimeError("云盘未挂载。仅临时使用时可取消 SAVE_TO_DRIVE 后重跑 ③。")
        data = Path("/content/drive/MyDrive/H3Toybox_Lite")
    output_root = data / "output"
    (output_root / "H3Toybox").mkdir(parents=True, exist_ok=True)
    (COMFY / "input").mkdir(exist_ok=True)
    cfg_path = data / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    cfg.update(comfy_url="http://127.0.0.1:8188", comfy_input_dir=str(COMFY / "input"),
               skills_dir="/content/t8-enhancer/directional_skills", free_after_rewrite=True)
    cfg.pop("guides", None)
    cfg["agent"] = dict(cfg.get("agent") or {}, provider="gemini")
    installed = all((COMFY / "models" / f).is_file() for f in PH3)
    cfg["image"] = dict(cfg.get("image") or {}, engine="ph3", installed=installed)
    keyfile = (data if save_keys else LOCAL) / "secrets.json"
    # Keep a warm engine for UI-only reloads. Discover newly installed models after ②.
    signature = (str(output_root), tuple(sorted(str(p) for p in (COMFY / "models").rglob("*.safetensors"))))
    reuse = alive(state.get("comfy")) and state.get("signature") == signature
    if alive(state.get("toybox")) and alive(state.get("comfy")):
        with urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=5) as r:
            queue = json.load(r)
        if queue.get("queue_running") or queue.get("queue_pending"):
            raise RuntimeError("正在生成，请等队列结束再重跑 ③。打开手机网址可直接运行 ④。")
    stop(state.get("toybox"))
    tmp = cfg_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(cfg_path)
    if not reuse:
        stop(state.get("comfy"))
        print("正在启动 ComfyUI…")
        spawn(state, "comfy", ["main.py", "--listen", "127.0.0.1", "--port", "8188",
              "--output-directory", str(output_root)], COMFY, "http://127.0.0.1:8188/system_stats")
        state["signature"] = signature
    else:
        print("已沿用运行中的 ComfyUI。")
    spawn(state, "toybox", [str(ROOT / "launch.py")], APP, "http://127.0.0.1:8190/api/config",
          H3TOYBOX_PORT="8190", H3TOYBOX_DATA=str(data), H3TOYBOX_SECRETS=str(keyfile))
    print("已启用 H3 视频和音频。", "已安装 P-H3 生图。" if installed else "未安装 P-H3，已隐藏图片页。")
    print("作品和素材目录", data)
    if not drive_enabled:
        print("⚠️ 当前使用临时存储，请在运行环境释放前下载原片。")
    print("使用与 Colab 相同的 Google 账号打开。手机访问请运行 ④。")
    output.serve_kernel_port_as_window(8190, anchor_text="打开 H3 Toybox Lite")


def healthy(url):
    try:
        with urllib.request.urlopen(url + "/__health", timeout=4) as response:
            return response.read(16) == b"ok"
    except OSError:
        return False


def mobile(state):
    if not alive(state.get("toybox")):
        raise RuntimeError("请先运行 ③。")
    check_ports(state)
    if not alive(state.get("gate")):
        state["password"] = secrets.token_urlsafe(12)
        spawn(state, "gate", [str(ROOT / "authproxy.py")], ROOT,
              "http://127.0.0.1:8191/__health", H3_GATE_TOKEN=state["password"])
    if alive(state.get("tunnel")) and healthy(state["url"]):
        print("手机访问网址", state["url"])
        print("访问口令", state["password"])
        return
    stop(state.get("tunnel"))
    binary = LOCAL / "cloudflared"
    log = LOCAL / "tunnel.log"
    if not binary.is_file():
        tmp = binary.with_suffix(".download")
        subprocess.run(["wget", "-q", "-O", str(tmp),
                        "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"],
                       check=True, timeout=90)
        tmp.chmod(0o755)
        tmp.replace(binary)
    for delay in (0, 5, 12):
        time.sleep(delay)
        with log.open("w") as out:
            proc = subprocess.Popen([str(binary), "tunnel", "--no-autoupdate", "--url",
                                     "http://127.0.0.1:8191"], stdout=out, stderr=subprocess.STDOUT)
        state["tunnel"] = proc
        state["url"] = ""
        deadline = time.monotonic() + 75
        try:
            while alive(proc) and time.monotonic() < deadline:
                match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", log.read_text(errors="replace"))
                if match and healthy(match.group()):
                    state["url"] = match.group()
                    print("手机访问网址", state["url"])
                    print("访问口令", state["password"])
                    print("仅供本人使用，分享笔记本前请清除输出。")
                    return
                time.sleep(1)
        finally:
            if not state["url"]:
                stop(proc)
        if "429" not in log.read_text(errors="replace"):
            break
    print("手机隧道暂不可用。③ 的 Colab 入口仍可用，稍后单独重跑 ④ 即可。")
