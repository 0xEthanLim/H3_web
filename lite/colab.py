"""Colab runtime for H3 Toybox Lite. The notebook owns the process handles."""
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
COMFY = Path("/content/ComfyUI")
APP = Path("/content/minimax-h3-colab/toybox")
LOCAL = Path("/content/h3toybox_lite")
MOSS_GRAPH = runpy.run_path(str(ROOT / "moss_graph.py"))


STORAGE = runpy.run_path(str(ROOT / "storage_graph.py"))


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
    report_log(log)
    raise RuntimeError(f"{name} 未能启动，请查看 {log}")


class UpdateDeferred(Exception):
    pass


def check_busy():
    def read(port, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/{path}", timeout=5) as r:
            return json.load(r)

    def current():
        q = read(8188, "queue")
        return [row[1] for row in q["queue_running"]], q["queue_pending"]

    running, pending = current()
    if not running and not pending:
        return
    busy = "原服务继续运行。请在任务页取消等待项，等队列清空后重跑③。"
    if len(running) != 1 or pending:
        raise UpdateDeferred(busy)
    pid = running[0]
    def active():
        return [t for t in read(8190, "api/studio/queue")["items"] if t["state"] != "failed"]

    items = active()
    if len(items) != 1 or items[0].get("job") != pid or items[0]["state"] != "running":
        raise UpdateDeferred(busy)
    print(f"当前任务 {pid[:8]} 正在生成。停止会丢失本次进度，已完成作品保留。")
    if input("输入 STOP 并回车停止当前任务并更新，直接回车保留任务：").strip() != "STOP":
        raise UpdateDeferred("已保留任务，原服务继续运行。完成后请重跑③。")
    if current() != ([pid], []) or active() != items:
        raise UpdateDeferred("队列已变化，未发送停止指令。请核对后重跑③。")
    req = urllib.request.Request("http://127.0.0.1:8188/interrupt",
        data=json.dumps({"prompt_id":pid}).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        if r.status not in (200, 204):
            raise UpdateDeferred("停止未确认，请检查任务页。")
    print("已请求停止，正在等旧服务完成状态同步…")
    for _ in range(60):
        time.sleep(1)
        if current() == ([], []) and not active():
            return
    raise UpdateDeferred("旧服务尚未空闲，请核对任务页后重跑③。")


def launch(state, drive_enabled, save_keys, installed, weights, revision):
    if not (COMFY / "main.py").is_file() or not (APP / "server.py").is_file():
        raise RuntimeError("请先运行①②。")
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
    root = data
    output_root = root / STORAGE["WORKS"]
    data = root / STORAGE["SYSTEM"]
    (COMFY / "input").mkdir(exist_ok=True)
    cfg_path = data / "config.json"
    previous = cfg_path if cfg_path.is_file() else root / "config.json"
    cfg = json.loads(previous.read_text(encoding="utf-8")) if previous.is_file() else {}
    cfg.update(comfy_url="http://127.0.0.1:8188", comfy_input_dir=str(COMFY / "input"),
               skills_dir="/content/t8-enhancer/directional_skills", free_after_rewrite=True)
    cfg.pop("guides", None)
    cfg["agent"] = dict(cfg.get("agent") or {}, provider="gemini")
    if installed:
        if weights != MOSS_GRAPH["WEIGHTS"]:
            raise RuntimeError("Dirty-Moss 下载清单已更新，请重跑②③。")
        for key, meta in {**weights, **{k:v[3:] for k,v in MOSS_GRAPH["Q_FILES"].items()}}.items():
            path = COMFY / "models" / key
            if not path.is_file() or path.stat().st_size != meta[0]:
                raise RuntimeError(f"请重跑②补齐 {key}")
    cfg["image"] = MOSS_GRAPH["settings"](APP / "guides", installed)
    sft = COMFY / "models" / "diffusion_models" / MOSS_GRAPH["SFT"]
    cfg["image"]["sft_ready"] = bool(installed and sft.is_file() and sft.stat().st_size == MOSS_GRAPH["SFT_META"][0])
    keyfile = (data if save_keys else LOCAL) / "secrets.json"
    # Keep a warm engine for UI-only reloads. Discover newly installed models after ②.
    signature = (str(output_root), (COMFY / "comfy_extras/nodes_moss_image.py").stat().st_mtime_ns if installed else 0,
                 tuple(sorted((str(p), p.stat().st_mtime_ns) for p in (COMFY / "models").rglob("*.safetensors"))))
    reuse = alive(state.get("comfy")) and state.get("signature") == signature
    app_signature = (revision, signature, installed, save_keys)
    if alive(state.get("toybox")) and alive(state.get("comfy")):
        if reuse and state.get("app_signature") == app_signature:
            try:
                with urllib.request.urlopen("http://127.0.0.1:8190/api/config", timeout=5) as r:
                    if "config" in json.load(r):
                        print("已复用 ComfyUI 和 Toybox。")
                        return
            except (OSError, ValueError):
                pass
        check_busy()
    if alive(state.get("toybox")):
        for file, active in (("jobs.json", {"queued", "running", "joining"}),
                             ("agent_runs.json", {"queued", "planning", "generating"})):
            path = previous.parent / file
            if path.is_file() and any(j.get("status") in active for j in json.loads(path.read_text("utf8"))):
                raise UpdateDeferred("请打开网页等任务和短片合并结束，再运行③。")
        queue_path = previous.parent / "queue.json"
        if queue_path.is_file() and any(t["state"] != "failed" for t in json.loads(queue_path.read_text("utf8"))["items"]):
            raise UpdateDeferred("工作台仍有待处理的任务，请完成或取消后重跑③。")
    stop(state.get("toybox"))
    STORAGE["organize"](root)
    if not reuse:
        stop(state.get("comfy"))
        print("正在启动 ComfyUI…")
        spawn(state, "comfy", ["main.py", "--listen", "127.0.0.1", "--port", "8188",
              "--output-directory", str(output_root)], COMFY, "http://127.0.0.1:8188/system_stats")
        state["signature"] = signature
    else:
        print("已沿用运行中的 ComfyUI。")
    if installed:
        for node in ("TextEncodeQwenImage21", "QwenImage21Cache", "TextEncodeMOSSImageEdit", "EmptyFlux2LatentImage", "SkipLayerGuidanceDiTSimple",
                     "ImageScaleToTotalPixels", "LoraLoaderModelOnly", "ModelSamplingAuraFlow", "CLIPLoader"):
            with urllib.request.urlopen("http://127.0.0.1:8188/object_info/"+node, timeout=30) as r:
                info = json.load(r).get(node, {})
                option = {"TextEncodeMOSSImageEdit": "Moss-Image-Edit", "CLIPLoader": "moss_image"}.get(node)
                if not info or (option and option not in json.dumps(info["input"])):
                    raise RuntimeError(f"ComfyUI 缺少 {option or node}，请重跑①②③更新。")
    tmp = cfg_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(cfg_path)
    spawn(state, "toybox", [str(ROOT / "launch.py")], APP, "http://127.0.0.1:8190/api/config",
          H3_LITE_MOSS="1" if installed else "0", H3TOYBOX_PORT="8190", H3TOYBOX_DATA=str(data), H3TOYBOX_SECRETS=str(keyfile))
    state["app_signature"] = app_signature
    print("已启用 H3 视频和音频。", "已启用 Dirty-Moss 文生图 / Qwen Noct-Q V4 图生图（最多 4 张）。" if installed else "未安装图片模型，已隐藏图片页。")
    print("作品目录", output_root, "｜素材库", root / STORAGE["LIBRARY"])
    if not drive_enabled:
        print("⚠️ 当前使用临时存储，请在运行环境释放前下载原片。")


def mobile(state, force=False):
    check_ports(state)
    tunnel = runpy.run_path(str(ROOT / "tunnel.py"))
    return tunnel["connect"](state, ROOT, LOCAL, alive, stop, spawn, force)


def report_log(log):
    import re
    try:
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 2400))
            lines = f.read().decode("utf8", "replace").splitlines()
        for line in lines[-18:]:
            if not re.search(r"(?i)token|api.?key|password|secret|authorization|https?://|[?&]k=", line):
                print(line[:360])
    except OSError:
        pass


def status(state):
    import shutil
    try:
        gpu = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.used,memory.total",
              "--format=csv,noheader,nounits"], text=True, timeout=5, stderr=subprocess.DEVNULL)
        name, used, total = gpu.splitlines()[0].split(", ")
        print(f"{name} · 显存 {int(used)/1024:.1f}/{int(total)/1024:.1f} GiB · 磁盘可用 {shutil.disk_usage(LOCAL.parent).free/2**30:.1f} GiB")
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        print("未能读取 GPU 或磁盘状态。")
    print(" · ".join(k + (" 在线" if alive(state.get(k)) else " 未启动") for k in ("comfy", "toybox", "gate", "tunnel")))


def start(state, drive_enabled, save_keys, installed, weights, revision, public, force=False):
    try:
        serve(state, drive_enabled, save_keys, installed, weights, revision, public, force)
    except UpdateDeferred as exc:
        print("暂缓更新 ·", exc)
        return
    except Exception:
        print("启动异常，自动诊断")
        status(state)
        if installed:
            for key, meta in {**weights, **{k:v[3:] for k,v in MOSS_GRAPH["Q_FILES"].items()}}.items():
                path = COMFY / "models" / key
                if not path.is_file() or path.stat().st_size != meta[0]:
                    print("缺少或大小异常", key)
        raise
    print("✅ H3 Toybox Lite · MiniMax H3", "＋ Dirty-Moss BF16" if installed else "",
          "· 云盘已连接" if drive_enabled else "· 临时存储")
    status(state)


def serve(state, drive_enabled, save_keys, installed, weights, revision, public, force):
    launch(state, drive_enabled, save_keys, installed, weights, revision)
    if not public:
        stop(state.get("tunnel"))
        stop(state.get("gate"))
        state.pop("url", None)
        state.pop("password", None)
    if public:
        try:
            if mobile(state, force=force):
                return
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            print("公网入口启动失败，保留当前生成服务。", exc)
    from google.colab import output
    print("以下为当前 Colab 会话内的网页。")
    output.serve_kernel_port_as_iframe(8190, width="100%", height=780)
