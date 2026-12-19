"""Lite installer. Run from the same main-branch archive as the notebook launcher."""
from pathlib import Path
import hashlib
import os
import shutil
import time
import requests
from huggingface_hub import hf_hub_download
from tqdm.auto import tqdm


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


def _dirty_download(url, path, size):
    # Use a separate request for the storage provider. Never forward the Civitai key.
    offset = path.stat().st_size if path.is_file() else 0
    if offset == size:
        return
    if offset > size:
        offset = 0
    try:
        headers = {"Authorization": "Bearer " + _civitai_key(), "User-Agent": "Mozilla/5.0"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        response = requests.get(url, headers=headers, stream=True, allow_redirects=False, timeout=(20, 120))
        if response.is_redirect:
            direct = response.headers.get("Location", "")
            response.close()
            if not direct.startswith("https://") or "/login" in direct:
                raise RuntimeError("Civitai 需要登录，请检查 CIVITAI_TOKEN 授权后重跑②。")
            response = requests.get(direct, stream=True, headers={"Range": f"bytes={offset}-"} if offset else {},
                                    timeout=(20, 120))
        with response as r:
            if r.status_code not in (200, 206) or "text/html" in r.headers.get("Content-Type", ""):
                raise RuntimeError(f"Civitai 未返回模型（HTTP {r.status_code}），请核对下载权限和 CIVITAI_TOKEN。")
            if r.status_code == 200:
                offset = 0
            elif not r.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                raise RuntimeError("Dirty-Moss 续传位置不符，请重跑②。")
            with path.open("ab" if offset else "wb") as f, tqdm(total=size, initial=offset, unit="B",
                    unit_scale=True, unit_divisor=1024, desc="Dirty-Moss") as bar:
                for chunk in r.iter_content(4 << 20):
                    f.write(chunk)
                    bar.update(len(chunk))
    except requests.RequestException:
        raise RuntimeError("Dirty-Moss 下载中断，重跑②可续传。") from None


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

    files.update({k: v for k, v in VIDEO.items() if rewriter or "rewriter" not in k})

    def sized(path, size):
        return path is not None and path.is_file() and path.stat().st_size == size

    models = comfy / "models"
    required = sum(info[3] for key, info in files.items() if not sized(models / key, info[3]))
    dirty = models / "diffusion_models" / moss["UNET"]
    partial = dirty.with_suffix(".safetensors.part")
    dirty_size = moss["WEIGHTS"]["diffusion_models/" + moss["UNET"]][0]
    if images and not sized(dirty, dirty_size) and partial.is_file() and partial.stat().st_size <= dirty_size:
        required -= partial.stat().st_size
    free = shutil.disk_usage("/content").free
    print(f"缺少 {required/2**30:.2f} GiB 权重，可用 {free/2**30:.2f} GiB。已存在的权重保留。")
    if free < required:
        raise RuntimeError("磁盘不足，请释放空间后重跑②。只用视频可取消 INSTALL_IMAGE。")
    for key, (repo, remote, rev, size, sha) in files.items():
        target = models / key
        cached = cache / target.name if cache else None
        target.parent.mkdir(parents=True, exist_ok=True)
        if not sized(target, size):
            tmp = target.with_suffix(".safetensors.part")
            if target.name == moss["UNET"] and not cached:
                mounted = Path("/content/drive/MyDrive/H3_models") / target.name
                if sized(mounted, size):
                    cached = mounted
            if sized(cached, size):
                print("从云盘复制", target.name)
                shutil.copyfile(cached, tmp)
            elif target.name == moss["UNET"]:
                _dirty_download(moss["DIRTY_URL"], tmp, size)
            else:
                got = Path(hf_hub_download(repo_id=repo, filename=remote, revision=rev, local_dir="/content/hf"))
                got.replace(tmp)
            if not sized(tmp, size):
                raise RuntimeError(f"{target.name} 大小不符，重跑②继续下载。")
            print("校验", target.name)
            with tmp.open("rb") as fp:
                digest = hashlib.file_digest(fp, "sha256").hexdigest()
            if digest != sha:
                tmp.unlink()
                raise RuntimeError(f"{target.name} SHA-256 不符，请检查云盘同名缓存文件，移走损坏的缓存后重跑②。")
            tmp.replace(target)
        if cached and not sized(cached, size):
            print("写入云盘缓存", target.name)
            partial = cached.with_suffix(".safetensors.part")
            shutil.copyfile(target, partial)
            partial.replace(cached)
        print("✓", target.name)

    guides = app / "guides"
    guides.mkdir(exist_ok=True)
    for guide in ("VIDEO_PROMPT_WRITING_GUIDE_ref_en.md", "VIDEO_PROMPT_WRITING_GUIDE_base_en.md"):
        if not (guides / guide).is_file():
            got = hf_hub_download(repo_id="MiniMaxAI/MiniMax-H3", filename="docs/" + guide, local_dir="/content/hf")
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
print("✅ H3" + (" + Dirty-Moss 文生图、单图和多图编辑" if MOSS else "") +
      f" 已就绪，用时 {(time.monotonic()-_start_download)/60:.1f} 分钟。请运行③。")
