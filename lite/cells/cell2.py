"""Lite installer. Run from the same main-branch archive as the notebook launcher."""
from pathlib import Path
import hashlib
import os
import shutil
import time
import requests
from huggingface_hub import hf_hub_download
import inspect
import threading
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from collections import deque
from tqdm import tqdm
from IPython.display import display, Markdown, clear_output


# Keep video weights independent of the optional MOSS graph.
VIDEO = {
    "diffusion_models/Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors": (
        "OliviaRossi/Minimax-h3_Singularity-x-10Eros-Max_PRISM", "Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors",
        "f35f94f7a09d48f637649f665a4d468784187468", 20285875632, "a8023aa1770ffaf689e5141f655a0a4cd6688296f67fa01819d6f4b06a77f188"),
    "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors": (
        "Comfy-Org/MiniMax-H3", "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        "54472221d27c695fca9621b0c3ed52f06c4af707", 15687142551, "35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6"),
    "vae/minimax_h3_video_vae_int8_convrot.safetensors": (
        "Comfy-Org/MiniMax-H3", "vae/minimax_h3_video_vae_int8_convrot.safetensors",
        "54472221d27c695fca9621b0c3ed52f06c4af707", 2811065184, "52a2c8c73583c86e4f41cdcce3a6ad0ea562987bc0bf3d60a0cef5f5c8e60c0e"),
    "vae/minimax_h3_audio_vae_fp32.safetensors": (
        "Comfy-Org/MiniMax-H3", "vae/minimax_h3_audio_vae_fp32.safetensors",
        "54472221d27c695fca9621b0c3ed52f06c4af707", 605254808, "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48"),
    "loras/pika_h3_flex_ref2va_v1_bf16.safetensors": (
        "Comfy-Org/MiniMax-H3", "loras/pika_h3_flex_ref2va_v1_bf16.safetensors",
        "54472221d27c695fca9621b0c3ed52f06c4af707", 1956172304, "de3745ceb7d8d5c20898dd8fa3a05f1c0b00089ccd55297b2a8bab95c766b0e0"),
    "loras/minimax_h3_turbo_v4_step600_ema_DasiwaREF2VAHybridV1_0_curveproj1025_compat_v001.safetensors": (
        "dseditor/minimax-h3-studio-assets", "loras/minimax_h3_turbo_v4_step600_ema_DasiwaREF2VAHybridV1_0_curveproj1025_compat_v001.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 794888704, "a117f18682a22a0381cadd9832da0afe9912f604305b3e44310b5aa1919734cc"),
    "loras/MysticXXX_MMH3-V2.safetensors": (
        "dseditor/minimax-h3-studio-assets", "loras/MysticXXX_MMH3-V2.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 172057936, "2fc32615f20465e0831a5c8069df4006422fc9638a0b7faa216e04a6ddfee8de"),
    "loras/H3_Combat_V2.safetensors": (
        "dseditor/minimax-h3-studio-assets", "loras/H3_Combat_V2.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 155110280, "5b3edb09e9d6029439badf9bc9db4ba4a355ae679b0810888de82c4793c0bac8"),
    "loras/Motion_Repair.safetensors": (
        "dseditor/minimax-h3-studio-assets", "loras/Motion_Repair.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 155110272, "a678a3657cefd5c2c2712f892da2f71be53c3f252e335557e918854f8abc579f"),
    "loras/H3_SPEED_slider.safetensors": (
        "dseditor/minimax-h3-studio-assets", "loras/H3_SPEED_slider.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 149166648, "381a6b14c126e891d6bcc823852881c8376b85df12651cac1f0beca0780b7f8e"),
    "semantic_bridge/t8_compat/BUNNY_H3_ActionLogic_Bridge_V1_T8_Compat.safetensors": (
        "dseditor/minimax-h3-studio-assets", "semantic_bridge/t8_compat/BUNNY_H3_ActionLogic_Bridge_V1_T8_Compat.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 22046928, "601769d0c6311628840a7bc5896b2a1035661f0ae2bddc602b782b955c95d3d8"),
    "latent_upscale_models/minimax_h3_latent_upscaler_3d_fp16_V2.safetensors": (
        "dseditor/minimax-h3-studio-assets", "latent_upscale_models/minimax_h3_latent_upscaler_3d_fp16_V2.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 690592672, "043e5a48e161610ef6c3ea974645220354d06fa618abca15f76d084812eb55c2"),
    "text_encoders/minimax_h3_rewriter_ref2va_qwen3.5_9b_w4a8.safetensors": (
        "dseditor/minimax-h3-studio-assets", "text_encoders/minimax_h3_rewriter_ref2va_qwen3.5_9b_w4a8.safetensors",
        "1feae43759ca3af96d528a4312c48665d9f88811", 7343591088, "7c893fc3261e3362bf3975abf8ce60df54cbc57b03369eaa3eb1044adf0f5a1b"),
}


def _civitai_key():
    names = ("CIVITAI_TOKEN", "CIVITAI_API_KEY", "CIVITAI_API_TOKEN")
    for name in names:
        key = os.environ.get(name, "").strip()
        if key:
            return key
    from google.colab import userdata
    problem = "未添加 CIVITAI_TOKEN。请在 Colab 左侧 🔑 密钥添加此项并打开「笔记本访问权限」。"
    for name in names:
        try:
            key = (userdata.get(name) or "").strip()
            if key:
                return key
            problem = f"{name} 的值为空，请填写 Civitai API Key。"
        except Exception as exc:
            kind = type(exc).__name__
            if kind == "NotebookAccessError":
                problem = f"已找到 {name}，请在 Colab 左侧 🔑 密钥打开该项的「笔记本访问权限」。"
            elif kind not in ("SecretNotFoundError", "KeyError"):
                problem = f"读取 {name} 失败（{kind}），请检查 Colab 密钥连接和访问权限。"
    raise RuntimeError(problem + " 然后重跑②。已有原版底模也可放在 MyDrive/H3_models/Dirty-Moss.safetensors 并勾选 USE_DRIVE_CACHE。")


def _hf_key():
    key = os.environ.get("HF_TOKEN", "").strip()
    if not key:
        try:
            from google.colab import userdata
            key = (userdata.get("HF_TOKEN") or "").strip()
        except Exception:
            pass
    return key or None


def _length(p):
    return p.stat().st_size if p is not None and p.is_file() else 0


def _dirty_download(url, path, size, token, report, serial):
    # Leave contiguous bytes in .part, and the second range in its own resumable file.
    half = size // 2
    tail = path.with_suffix(".part.tail")
    if _length(path) == size:
        tail.unlink(missing_ok=True)
        return
    if _length(path) > size:
        path.unlink()
    auth = {"Authorization": "Bearer " + token, "User-Agent": "Mozilla/5.0"}
    with requests.get(url, headers=auth, stream=True, allow_redirects=False, timeout=(20,120)) as r:
        if r.is_redirect:
            direct = r.headers["Location"]
            if not direct.startswith("https://") or "/login" in direct:
                raise RuntimeError("请检查 CIVITAI_TOKEN 登录授权。")
        else:
            r.raise_for_status()
            direct = url

    def fetch(lo, hi, dest, split):
        offset = lo + _length(dest)
        if offset >= hi:
            return True
        headers = {"Range": f"bytes={offset}-{hi-1}", "Accept-Encoding":"identity"}
        if direct == url:
            headers.update(auth)
        with requests.get(direct, headers=headers, stream=True, timeout=(20,120), allow_redirects=False) as r:
            if split and r.status_code in (200,416):
                return False
            r.raise_for_status()
            if "text/html" in r.headers.get("Content-Type",""):
                raise RuntimeError("Civitai 返回登录页，请检查 CIVITAI_TOKEN。")
            if r.status_code == 206:
                if r.headers.get("Content-Range") != f"bytes {offset}-{hi-1}/{size}":
                    if split:
                        return False
                    raise RuntimeError("Dirty-Moss 续传范围异常")
            elif r.status_code == 200 and not split:
                offset = 0
            else:
                raise RuntimeError("Civitai 未返回有效文件")
            with dest.open("ab" if offset > lo else "wb") as out:
                for block in r.iter_content(4 << 20):
                    if offset + len(block) > hi:
                        raise RuntimeError("下载长度超过模型清单")
                    out.write(block)
                    offset += len(block)
                    report(_length(path) + (_length(tail) if split else 0))
            if offset != hi:
                raise requests.ConnectionError("incomplete")
        return True

    if _length(path) <= half and not serial:
        if _length(tail) > size-half:
            tail.unlink()
        with ThreadPoolExecutor(2) as pool:
            parts = [pool.submit(fetch,0,half,path,True),pool.submit(fetch,half,size,tail,True)]
            ok = [f.result() for f in parts]
        if all(ok):
            with path.open("ab") as out, tail.open("rb") as src:
                shutil.copyfileobj(src,out,4 << 20)
            tail.unlink()
            return
    tail.unlink(missing_ok=True)
    fetch(0,size,path,False)


def _run_downloads(files, models, cache, moss, hf_key):
    todo, done, progress, stages = [], [], {}, {}
    civ = None
    required = 0
    for key, info in files.items():
        target = models / key
        size = info[3]
        target.parent.mkdir(parents=True,exist_ok=True)
        cached = cache / target.name if cache else None
        tmp = target.with_suffix(".safetensors.part")
        dirty = target.name == moss["UNET"]
        if _length(target) == size and (not cache or _length(cached)==size):
            done.append(key)
            continue
        if dirty and not cache:
            mounted = Path("/content/drive/MyDrive/H3_models") / target.name
            if _length(mounted)==size:
                cached = mounted
        if _length(target)!=size:
            required += max(0,size-min(size,_length(tmp)))
            if dirty and _length(tmp)!=size and _length(cached)!=size:
                civ = _civitai_key()
        todo.append((key,info,target,tmp,cached,dirty))
        progress[key] = 0
    free = shutil.disk_usage(models).free
    total = sum(files[x[0]][3] for x in todo)
    print(f"已复用 {len(done)}/{len(files)} 项 · 待处理 {total/2**30:.2f} GiB · 磁盘可用 {free/2**30:.2f} GiB")
    if free < required:
        raise RuntimeError("剩余空间不足，请释放空间后重跑②。")
    if not todo:
        return
    todo.sort(key=lambda x:(not x[-1],-x[1][3]))
    panel = display(Markdown("准备下载…"),display_id=True)
    start = time.monotonic()
    history = deque([(start,0)],maxlen=12)
    throttle = threading.Event()
    stop = threading.Event()
    cooldown = [0.]
    def download(item):
        key,(repo,remote,rev,size,sha),target,tmp,cached,dirty = item
        def report(n):
            progress[key] = min(n,size)
        class Meter(tqdm):
            def __init__(self,*args,**kw):
                kw.pop("name",None)
                kw.update(disable=False,leave=False,mininterval=3600)
                super().__init__(*args,**kw)
            def display(self,*args,**kw):
                pass
            def update(self,n=1):
                self.n += n
                report(self.n)
            # Xet detects aggregation via update_transfer and expects both hooks.
            # Only reconstruction bytes advance the unified file progress.
            def update_transfer(self, *args, **kw):
                pass
            def set_transfer_postfix_str(self, *args, **kw):
                pass
        if _length(target)==size or _length(tmp)==size:
            report(size)
            return item
        if _length(cached)==size:
            stages[key]="读取云盘"
            with cached.open("rb") as src,tmp.open("wb") as out:
                while block:=src.read(4<<20):
                    out.write(block)
                    report(out.tell())
            return item
        for attempt in range(5):
            if stop.wait(max(0,cooldown[0]-time.monotonic())):
                raise RuntimeError("下载已停止")
            stages[key]="下载" if not attempt else f"续传 {attempt}"
            try:
                if dirty:
                    _dirty_download(moss["DIRTY_URL"],tmp,size,civ,report,throttle.is_set() or attempt>=3)
                else:
                    opts = {"tqdm_class":Meter} if "tqdm_class" in inspect.signature(hf_hub_download).parameters else {}
                    got=Path(hf_hub_download(repo_id=repo,filename=remote,revision=rev,
                             local_dir="/content/hf",token=hf_key,**opts))
                    got.replace(tmp)
                report(size)
                return item
            except Exception as exc:
                resp=getattr(exc,"response",None)
                code=getattr(resp,"status_code",0)
                limited=code==429 or "429" in str(exc) or "too many requests" in str(exc).lower()
                if attempt==4 or code in (401,404) or (code==403 and not dirty):
                    raise RuntimeError(f"{target.name} 下载失败（{code or type(exc).__name__}），请检查权限或重跑②续传。") from None
                delay=2**(attempt+1)
                if limited:
                    throttle.set()
                    retry=getattr(resp,"headers",{}).get("Retry-After","")
                    delay=max(delay,int(retry) if retry.isdigit() else 15)
                    cooldown[0]=max(cooldown[0],time.monotonic()+delay)
                stages[key]=f"等待 {delay}s 后重试"
                if stop.wait(delay):
                    raise RuntimeError("下载已停止") from None

    def verify(item):
        key,(_,_,_,size,sha),target,tmp,cached,_=item
        if _length(target)!=size:
            stages[key]="校验 SHA-256"
            if _length(tmp)!=size:
                raise RuntimeError(f"{target.name} 文件不完整，请重跑②。")
            with tmp.open("rb") as fp:
                digest=hashlib.file_digest(fp,"sha256").hexdigest()
            if digest!=sha:
                tmp.unlink()
                raise RuntimeError(f"{target.name} 校验失败，请检查云盘同名缓存后重跑②。")
            tmp.replace(target)
        if cache and _length(cached)!=size:
            stages[key]="写入云盘"
            partial=cached.with_suffix(".safetensors.part")
            shutil.copyfile(target,partial)
            partial.replace(cached)
        stages[key]="完成"
        done.append(key)

    def draw():
        now=time.monotonic()
        n=sum(progress.values())
        if now-history[-1][0]>=0.8:
            history.append((now,n))
        rate=max(0,n-history[0][1])/max(.1,now-history[0][0])
        eta=f"{(total-n)/rate:.0f} 秒" if rate and total>n else "收尾中" if total==n else "计算中"
        lines=[f"**权重处理 {100*n/total:.1f}%** · {n/2**30:.2f}/{total/2**30:.2f} GiB · 已就绪 {len(done)}/{len(files)}",
               f"近段处理速度 {rate/1e6:.1f} MB/s · 传输剩余 {eta} · 已用 {now-start:.0f} 秒"]
        if throttle.is_set():
            lines.append("检测到限流，后续按单文件处理")
        for key,stage in list(stages.items()):
            if stage not in ("完成","待校验"):
                lines.append(f"{stage} · {100*progress[key]/files[key][3]:.0f}% · `{Path(key).stem[:42]}`")
        content = Markdown(("  "+chr(10)).join(lines))
        if hasattr(panel, "update"):
            panel.update(content)
        else:
            clear_output(wait=True)
            display(content)

    with ThreadPoolExecutor(3) as net, ThreadPoolExecutor(1) as checks:
        active, verifying=set(),set()
        try:
            while todo or active or verifying:
                while todo and len(active)<(1 if throttle.is_set() else 3):
                    active.add(net.submit(download,todo.pop(0)))
                finished,_=wait(active|verifying,timeout=1,return_when=FIRST_COMPLETED)
                for f in finished:
                    item=f.result()
                    if f in active:
                        active.remove(f)
                        stages[item[0]]="待校验"
                        verifying.add(checks.submit(verify,item))
                    else:
                        verifying.remove(f)
                draw()
        finally:
            stop.set()
    print(f"权重处理完成 · 平均 {total/1e6/max(.01,time.monotonic()-start):.1f} MB/s（含缓存、校验）")


def _install_lite(bundle, use_drive, rewriter, images):
    root = bundle.namelist()[0].split("/")[0]
    name = root + "/lite/moss_graph.py"
    moss = {}
    exec(compile(bundle.read(name), name, "exec"), moss)
    comfy = Path("/content/ComfyUI")
    app = Path("/content/minimax-h3-colab/toybox")
    if not (comfy / "main.py").is_file() or not (app / "server.py").is_file():
        raise RuntimeError("请先运行①安装 ComfyUI 和 H3 Toybox。")
    cache = None
    if use_drive:
        from google.colab import drive
        drive.mount("/content/drive")
        cache = Path("/content/drive/MyDrive/H3_models")
        cache.mkdir(parents=True, exist_ok=True)
    files = {}
    if images:
        nodes = comfy / "comfy_extras/nodes_moss_image.py"
        if not nodes.is_file() or "TextEncodeMOSSImageEdit" not in nodes.read_text(encoding="utf-8"):
            raise RuntimeError("ComfyUI 缺少 MOSS 编辑节点。请重跑①更新 ComfyUI，然后运行②③。")
        for key, (size, sha) in moss["WEIGHTS"].items():
            files[key] = ("Comfy-Org/MOSS-Image", key, moss["REVISION"], size, sha)
        files.update(moss["Q_FILES"])
        if globals().get("INSTALL_SFT", False):
            key = "diffusion_models/" + moss["SFT"]
            files[key] = ("Comfy-Org/MOSS-Image", key, moss["REVISION"], *moss["SFT_META"])

    files.update({k: v for k, v in VIDEO.items() if rewriter or "rewriter" not in k})

    hf_key = _hf_key()
    print("Hugging Face ·", "已读取 HF_TOKEN" if hf_key else "匿名访问")
    _run_downloads(files, comfy/"models", cache, moss, hf_key)

    guides = app / "guides"
    guides.mkdir(exist_ok=True)
    for guide in ("VIDEO_PROMPT_WRITING_GUIDE_ref_en.md", "VIDEO_PROMPT_WRITING_GUIDE_base_en.md"):
        if not (guides / guide).is_file():
            got = hf_hub_download(repo_id="MiniMaxAI/MiniMax-H3", filename="docs/" + guide, token=hf_key, local_dir="/content/hf")
            shutil.copyfile(got, guides / guide)
    if images:
        (guides / "moss_t2i.txt").write_text("用简体中文描述主体、构图、环境、光线和风格，保留指定文字。", encoding="utf-8")
        (guides / "moss_edit.txt").write_text(
            "第一张是底图，其他为参考。<imageN> 对应 Picture N，保留原始编号，描述修改目标和不变的细节。"
            "请用简体中文写编辑指令，引用图片使用 Picture 1、Picture 2 等。", encoding="utf-8")
    return moss["WEIGHTS"] if images else {}


globals().pop("MOSS", None)
_start_download = time.monotonic()
MOSS = _install_lite(_bundle, USE_DRIVE_CACHE, INCLUDE_REWRITER, INSTALL_IMAGE)
globals().pop("QWEN", None)
print("✅ H3" + (" + Dirty-Moss 文生图、Qwen 图生图" if MOSS else "") +
      f" 已就绪，用时 {(time.monotonic()-_start_download)/60:.1f} 分钟。请运行③。")
