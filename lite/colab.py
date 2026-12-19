"""Colab runtime for H3 Toybox Lite. The notebook owns the process handles."""
import json
import os
from pathlib import Path
import runpy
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
DRIVE = Path("/content/drive")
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


def batch_command(state, action):
    req = urllib.request.Request(f"http://127.0.0.1:8190/internal/drive-batch/{action}", data=b"",
        headers={"X-H3-Batch-Token": state["batch_token"]})
    with urllib.request.urlopen(req, timeout=20) as reply:
        return json.load(reply)


def check_busy(jobs_path):
    def read(port, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/{path}", timeout=5) as r:
            return json.load(r)

    def current():
        q = read(8188, "queue")
        return tuple([row[1] for row in q[key]] for key in ("queue_running", "queue_pending"))

    running, pending = current()
    if not running and not pending:
        return
    busy = "原服务继续运行。请在任务页取消等待项，等队列清空后重跑③。"
    if len(running) + len(pending) != 1:
        raise UpdateDeferred(busy)
    pid = (running or pending)[0]
    def active():
        return [t for t in read(8190, "api/studio/queue")["items"] if t["state"] != "failed"]

    items = active()
    jobs = json.loads(jobs_path.read_text("utf8")) if jobs_path.is_file() else []
    known = any(j["id"] == pid and j["status"] in ("queued", "running") for j in jobs)
    if not known or any(t.get("job") != pid or t["state"] != "running" for t in items):
        raise UpdateDeferred(busy)
    print(f"当前任务 {pid[:8]} {'正在生成' if running else '正在排队'}。停止会丢失本次进度，已完成作品保留。")
    if input("输入 STOP 并回车停止当前任务并更新，直接回车保留任务：").strip() != "STOP":
        raise UpdateDeferred("已保留任务，原服务继续运行。完成后请重跑③。")
    if current() != (running, pending) or active() != items:
        raise UpdateDeferred("队列已变化，未发送停止指令。请核对后重跑③。")
    path, body = ("interrupt", {"prompt_id": pid}) if running else ("queue", {"delete": [pid]})
    req = urllib.request.Request(f"http://127.0.0.1:8188/{path}",
        data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        if r.status not in (200, 204):
            raise UpdateDeferred("停止未确认，请检查任务页。")
    print("已请求停止，正在等旧服务完成状态同步…")
    for _ in range(60):
        time.sleep(1)
        if current() == ([], []):
            return
    raise UpdateDeferred("旧服务尚未空闲，请核对任务页后重跑③。")


def launch(state, drive_enabled, save_keys, installed, weights, revision, wait_for_batch=False):
    if not (COMFY / "main.py").is_file() or not (APP / "server.py").is_file():
        raise RuntimeError("请先运行①②。")
    check_ports(state)
    if "h3-media-delete" in (APP / "server.py").read_text(encoding="utf-8"):
        raise RuntimeError("检测到完整版后端。请使用独立运行环境，避免混用。")
    LOCAL.mkdir(exist_ok=True)
    data = LOCAL / "data"
    if drive_enabled:
        from google.colab import drive
        drive.mount(str(DRIVE))
        if not DRIVE.is_mount() or not (DRIVE / "MyDrive").is_dir():
            raise RuntimeError("云盘未挂载。仅临时使用时可取消 SAVE_TO_DRIVE 后重跑 ③。")
        data = DRIVE / "MyDrive/H3Toybox_Lite"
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
                if batch_command(state, "ping").get("ok"):
                    print("已复用 ComfyUI 和 Toybox。")
                    return
            except (KeyError, OSError, ValueError):
                pass
        check_busy(previous.parent / "jobs.json")
    if alive(state.get("toybox")):
        for file, active in (("jobs.json", {"joining"}),
                             ("agent_runs.json", {"queued", "planning", "generating"})):
            path = previous.parent / file
            if path.is_file() and any(j.get("status") in active for j in json.loads(path.read_text("utf8"))):
                raise UpdateDeferred("请打开网页等任务和短片合并结束，再运行③。")
        queue_path = previous.parent / "queue.json"
        if queue_path.is_file() and any(
                t["state"] not in ("failed", "running") or (t["state"] == "running" and not t.get("job"))
                for t in json.loads(queue_path.read_text("utf8"))["items"]):
            raise UpdateDeferred("工作台仍有待处理的任务，请完成或取消后重跑③。")
        if not reuse and alive(state.get("comfy")):
            # Collect any finished engine history before restarting ComfyUI.
            jobs_path = previous.parent / "jobs.json"
            if jobs_path.is_file() and any(j.get("status") in ("queued", "running") for j in json.loads(jobs_path.read_text("utf8"))):
                raise UpdateDeferred("请等旧服务核对本次生成结果，再重跑③。")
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
    state["batch_token"] = secrets.token_urlsafe(32)
    spawn(state, "toybox", [str(ROOT / "launch.py")], APP, "http://127.0.0.1:8190/api/config",
          H3_LITE_MOSS="1" if installed else "0", H3TOYBOX_PORT="8190", H3TOYBOX_DATA=str(data),
          H3TOYBOX_SECRETS=str(keyfile), H3_LITE_BATCH_TOKEN=state["batch_token"],
          H3_LITE_WAIT_FOR_BATCH="1" if wait_for_batch else "0")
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


def batch_progress(state):
    deadline = time.monotonic() + 600
    previous = None
    errors = 0
    while True:
        if not alive(state.get("toybox")) or not alive(state.get("comfy")):
            raise RuntimeError("生成服务已退出，无法确认本批次结果。请检查③的启动日志和 Drive 作品目录。")
        try:
            report = batch_command(state, "poll")
        except (OSError, ValueError) as exc:
            errors += 1
            if errors >= 3:
                raise RuntimeError("无法读取任务或校验成品。请检查工作台队列和 Drive 连接。") from exc
        else:
            errors = 0
            if report.get("ready"):
                return report
            accepted, pending = report["accepted"], report["pending"]
            if not accepted and time.monotonic() >= deadline:
                return None
            if (accepted, pending) != previous:
                if accepted:
                    print(f"本批已接收 {accepted} 项 · {pending} 项仍在排队或执行", flush=True)
                previous = accepted, pending
        time.sleep(3)


def finish_drive_batch(state):
    from google.colab import drive
    try:
        report = batch_progress(state)
    except (Exception, KeyboardInterrupt):
        try:
            batch_command(state, "release")
        except (OSError, ValueError):
            pass
        raise
    if report is None:
        batch_command(state, "release")
        print("10 分钟内没有收到任务，③结束等待。需要批量同步时重跑③。", flush=True)
        return

    print("本批任务已结束，正在等待 Drive 上传完成…", flush=True)
    try:
        if not DRIVE.is_mount():
            raise RuntimeError("Drive 尚未挂载。")
        drive.flush_and_unmount()
        if DRIVE.is_mount():
            raise RuntimeError("Drive 仍处于挂载状态。")
    except Exception as exc:
        raise RuntimeError("未确认 Drive 同步完成。重跑勾选 WAIT_FOR_BATCH 的③可重试本批同步。") from exc

    print(f"Drive 已同步并卸载 · 完成 {report['done']} 项 · 已校验 {report['files']} 个成品 · "
          f"失败或不完整 {len(report['failed'])} 项 · 已取消 {report['cancelled']} 项。", flush=True)
    print("成品见「我的云端硬盘 / H3Toybox_Lite / 01_作品」。继续生成时重跑③重新挂载 Drive。", flush=True)
    batch_command(state, "synced")
    for issue in report["failed"]:
        print(issue, flush=True)
    if report["failed"]:
        raise RuntimeError("仍有失败或缺少成品的任务，请核对任务记录后重试。")


def start(state, drive_enabled, save_keys, installed, weights, revision, public, force=False, wait_for_batch=False):
    if wait_for_batch and not drive_enabled:
        raise ValueError("批次等待需要勾选 SAVE_TO_DRIVE。")
    try:
        launch(state, drive_enabled, save_keys, installed, weights, revision, wait_for_batch)
        batch = batch_command(state, "arm" if wait_for_batch else "release")
        if not batch.get("resume_sync"):
            serve(state, public, force)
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
    if wait_for_batch:
        if not batch.get("resume_sync"):
            print("③正在等待工作台的图片或视频任务。请在 10 分钟内提交，整批结束后会同步 Drive。", flush=True)
        finish_drive_batch(state)


def serve(state, public, force):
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
