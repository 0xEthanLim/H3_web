"""Dirty-Moss for Lite. This module is also read by the model installer in ②."""
import re
import threading
import hashlib
import json
import urllib.request
from pathlib import Path


UNET = "Dirty-Moss.safetensors"
SFT = "moss_image_sft_int8_convrot.safetensors"
SFT_META = (5413698958, "b4d1475bc7eeffd7b809e82ea13a1fba1fb85c4e18365af3813722faa5c0fe4f")
CLIP = "qwen3.5_9b_int8_convrot.safetensors"
VAE = "flux2-vae.safetensors"
EDIT = "moss_image_edit_lora_rank_64_bf16.safetensors"
REVISION = "2929efe3cdd506c0a430bcfca70a9a8d805cc095"
DIRTY_URL = "https://civitai.com/api/download/models/3423156?fileId=3317613"
WEIGHTS = {
    "diffusion_models/" + UNET: (10164673760, "c67a8edc95c709d00b1da68b98d376372923dd6a1c1bfbab1dee1baaf78de99e"),
    "text_encoders/" + CLIP: (9748121532, "32e3787472f708fa5f83624acbf5ef23f7fc89c439e05065ea57cfe5a97f025a"),
    "vae/" + VAE: (336211292, "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3"),
    "loras/" + EDIT: (297382216, "17a48b8c605dcffdedb92a2b887d18cf316505be90802717669fb6556098dcdf"),
}
Q_UNET = "NoctQ_V4_int8_convrot.safetensors"
Q_CLIP = "qwen3vl_8b_int8_convrot.safetensors"
Q_VAE = "qwen_image_2.1_vae_bf16.safetensors"
Q_REPO = "Comfy-Org/Qwen-Image-2.1"
Q_REV = "aacf31a6d48e707f352ecba714cee0680da3479b"
Q_FILES = {
    "diffusion_models/"+Q_UNET: ("Noctaluna/Noct-Q-Uncensored-Qwen-Image-2.1", Q_UNET,
        "a81b9af51120a78e285e57906f2250a2a02080e9", 7256784368, "4d92d5538253ab36e6a73b056cce5f697950f4303cb9e6686a3198d0ea13f9e8"),
    "text_encoders/"+Q_CLIP: (Q_REPO, "text_encoders/"+Q_CLIP, Q_REV, 9350798360,
        "8bfd0f6e12abf2d2d697ecc888e5e90b0d6741d6708f05799f53afa560452e8f"),
    "vae/"+Q_VAE: (Q_REPO, "vae/"+Q_VAE, Q_REV, 675509688,
        "bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9"),
}
MAX_REFS = 4
NEGATIVE = "worst quality, bad anatomy, watermark, jpeg artifact, extra fingers, bad hands, fused limbs"


def settings(guides, installed):
    return dict(engine="moss", installed=installed, unet=UNET, clip=CLIP, vae=VAE,
                edit_lora=EDIT, steps=25, cfg=2.0, edit_steps=30, edit_cfg=4.0,
                spec_t2i=str(guides / "moss_t2i.txt"), spec_edit=str(guides / "moss_edit.txt"))


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def options(req):
    edit = bool(req.get("tray"))
    a = req.get("advanced") or {}
    if not edit and (a.get("base") in ("qwen","pair","sft") or a.get("mask")):
        raise ValueError("编辑任务缺少参考图，请重新添加")
    qwen = edit and a.get("base","qwen") == "qwen"
    denoise = float(a.get("denoise", 1)) if edit else 1.0
    if denoise not in (0.55, 0.78, 1.0):
        raise ValueError("请选择有效的重绘幅度")
    v = dict(steps=int(a.get("steps",30 if edit and not qwen else 25)), cfg=float(a.get("cfg",1 if qwen else 4 if edit else 2)),
             strength=float(a.get("strength",1)), negative=str(a.get("negative","" if qwen else NEGATIVE)),
             sampler=a.get("sampler","euler" if edit else "er_sde"),
             scheduler=a.get("scheduler","normal" if edit and not qwen else "simple"),
             hires=not edit and bool(a.get("hires",req.get("image_size","1K")!="1K")))
    if not (1 <= v["steps"] <= 80 and 1 <= v["cfg"] <= 12 and 0.1 <= v["strength"] <= 2
            and len(v["negative"]) <= 3000 and v["sampler"] in ("er_sde","euler","dpmpp_2m")
            and v["scheduler"] in ("normal","simple","karras")):
        raise ValueError("采样参数超出范围")
    base = a.get("base", "qwen") if edit else "dirty"
    refine = float(a.get("refine", .15))
    if base not in ("dirty", "sft", "pair", "qwen") or not .05 <= refine <= .5:
        raise ValueError("请检查编辑底模或高清重绘参数")
    mask = a.get("mask") if edit else None
    if mask:
        if mask.get("id") != req["tray"][0]["id"] or req.get("aspect","auto") != "auto":
            raise ValueError("局部重绘请使用原首图并选择自动比例")
        lines = mask["lines"]
        if not 1 <= len(lines) <= 256 or sum(len(line) for line in lines) > 16000:
            raise ValueError("请涂抹要修改的区域，或缩减笔画")
        for line in lines:
            if len(line)<3 or len(line)%2==0 or not 1 <= line[0] <= 25 or not all(0<=x<=1 for x in line[1:]):
                raise ValueError("蒙版笔画无效")
    return dict(v, denoise=denoise, base=base, mask=mask, refine=refine)


def mask_file(folder, lines, w, h):
    from PIL import Image, ImageDraw
    canvas = Image.new("L", (w,h))
    draw = ImageDraw.Draw(canvas)
    for line in lines:
        radius = max(1, round(min(w,h)*line[0]/200))
        points = [(round(x*(w-1)),round(y*(h-1))) for x,y in zip(line[1::2],line[2::2])]
        draw.line(points, fill=255, width=2*radius, joint="curve")
        for x,y in points:
            draw.ellipse((x-radius,y-radius,x+radius,y+radius), fill=255)
    digest = hashlib.sha256(f"{w}x{h}".encode()+canvas.tobytes()).hexdigest()
    path = Path(folder) / f"lite_mask_{digest}.png"
    if not path.exists():
        canvas.save(path)
    return path.name


def prepare_canvas(g, cfg, a, w, h, source):
    denoise = a["denoise"]
    if denoise < 1 or a.get("mask"):
        g["ibase"] = node("ImageScale", image=[source, 0], upscale_method="lanczos",
                          width=w, height=h, crop="disabled" if a.get("mask") else "center")
        g["ie"] = node("VAEEncode", pixels=["ibase", 0], vae=["iv", 0])
    if a.get("mask"):
        name = mask_file(cfg["comfy_input_dir"], a["mask"]["lines"], w, h)
        g["imask"] = node("LoadImageMask", image=name, channel="red")
        g["inoisemask"] = node("SetLatentNoiseMask", samples=["ie",0], mask=["imask",0])
        g["isave"]["inputs"]["images"] = ["iblend",0]
        g["iblend"] = node("ImageCompositeMasked", destination=["ibase",0], source=["id",0],
                           mask=["imask",0], x=0, y=0, resize_source=False)


def image_graph(cfg, prompt, w, h, refs, seed):
    """Retain the upstream job tracker IDs and the output directory used by Lite."""
    im = cfg["image"]
    a = im.get("advanced") or options({"tray":refs,"image_size":"1K" if max(w,h)<=1024 else "2K"})
    if len(refs) > MAX_REFS:
        raise ValueError("图片编辑最多支持 4 张参考图")
    g = {
        "iu": node("UNETLoader", unet_name=im["unet"], weight_dtype="default"),
        "il": node("CLIPLoader", clip_name=im["clip"], type="moss_image", device="default"),
        "iv": node("VAELoader", vae_name=im["vae"]),
        "ie": node("EmptyFlux2LatentImage", width=w, height=h, batch_size=1),
        "isave": node("SaveImage", images=["id", 0], filename_prefix="H3Toybox/img"),
    }
    sampler = dict(model=["im", 0], positive=["ienc", 0], negative=["ineg", 0], seed=seed)
    samples = ["isamp", 0]
    if refs:
        if a.get("base") == "sft":
            if not im.get("sft_ready"):
                raise ValueError("请在新版②勾选 INSTALL_SFT 并运行②③")
            g["iu"]["inputs"]["unet_name"] = SFT
        # Comfy-Org image_moss_image_edit uses zero-based autogrow sockets on BOTH branches.
        g["ilo"] = node("LoraLoaderModelOnly", model=["iu", 0], lora_name=im["edit_lora"], strength_model=a["strength"])
        g["im"] = node("SkipLayerGuidanceDiTSimple", model=["ilo", 0], double_layers="",
                       single_layers="22", start_percent=0.0, end_percent=1.0)
        inputs = dict(clip=["il", 0], vae=["iv", 0], edit_format="Moss-Image-Edit", image_strength=1.0)
        for i, item in enumerate(refs):
            g[f"ir{i}"] = node("LoadImage", image=item["comfy_name"])
            g[f"isc{i}"] = node("ImageScaleToTotalPixels", image=[f"ir{i}", 0],
                                upscale_method="lanczos", megapixels=1.0 if i == 0 else 0.5,
                                resolution_steps=16)
            inputs[f"images.image_{i}"] = [f"isc{i}", 0]
        prompt = re.sub(r"<image(\d+)>", r"Picture \1", prompt, flags=re.I)
        g["ienc"] = node("TextEncodeMOSSImageEdit", prompt=prompt, **inputs)
        g["ineg"] = node("TextEncodeMOSSImageEdit", prompt=a["negative"], **inputs)
        denoise = a.get("denoise", 1.0)
        prepare_canvas(g, cfg, a, w, h, "ir0")
        g["isamp"] = node("KSampler", **sampler, latent_image=["inoisemask" if a.get("mask") else "ie", 0], steps=im["edit_steps"],
                          cfg=im["edit_cfg"], sampler_name=a["sampler"], scheduler=a["scheduler"], denoise=denoise)
    else:
        g["im"] = node("ModelSamplingAuraFlow", model=["iu", 0], shift=5.0)
        g["ienc"] = node("CLIPTextEncode", clip=["il", 0], text=prompt)
        g["ineg"] = node("CLIPTextEncode", clip=["il", 0], text=a["negative"])
        sampler.update(cfg=im["cfg"], sampler_name=a["sampler"], scheduler=a["scheduler"])
        g["isamp"] = node("KSampler", **sampler, latent_image=["ie", 0], steps=im["steps"], denoise=1.0)
        if a["hires"]:
            # Keep the requested size as the final output, even for a non-square aspect.
            def first(px):
                return max(32, round(px / 1.5 / 32) * 32)

            g["ie"]["inputs"].update(width=first(w), height=first(h))
            g["ibase"] = node("VAEDecode", samples=samples, vae=["iv", 0])
            g["iup"] = node("ImageScale", image=["ibase", 0], upscale_method="lanczos",
                            width=w, height=h, crop="disabled")
            g["ihi"] = node("VAEEncode", pixels=["iup", 0], vae=["iv", 0])
            g["irefine"] = node("KSampler", **dict(sampler,seed=(seed+1) % 2**53),
                                latent_image=["ihi", 0], steps=8, denoise=a.get("refine",.15))
            samples = ["irefine", 0]
    g["id"] = node("VAEDecode", samples=samples, vae=["iv", 0])
    return g


def check_image_wiring(entry, refs):
    """Check the graph recorded by Comfy, including each scale node and source filename."""
    ran = (entry.get("prompt") or [None, None, {}])[2]

    def follow(link):
        return ran.get(link[0], {}) if isinstance(link, list) and len(link) == 2 and link[1] == 0 else {}

    sample = ran.get("isamp", {}).get("inputs", {})
    guidance = follow(sample.get("model"))
    lora = follow(guidance.get("inputs", {}).get("model"))
    if refs and (lora.get("class_type") != "LoraLoaderModelOnly" or lora.get("inputs", {}).get("lora_name") != EDIT):
        return "没有加载 MOSS 编辑 LoRA，请重跑③。"
    for branch in ("positive", "negative"):
        enc = follow(sample.get(branch))
        for i, item in enumerate(refs):
            inp = enc.get("inputs", {})
            scaled = follow(inp.get(f"images.image_{i}"))
            src = follow(scaled.get("inputs", {}).get("image"))
            if (enc.get("class_type") != "TextEncodeMOSSImageEdit" or inp.get("vae") != ["iv", 0]
                    or scaled.get("class_type") != "ImageScaleToTotalPixels" or src.get("class_type") != "LoadImage"
                    or src.get("inputs", {}).get("image") != item["comfy_name"]):
                return f"第 {i+1} 张参考图未正确接入 MOSS 编辑节点（{branch}）。"
    return None


def install(server):
    if getattr(server, "_lite_moss", False):
        return
    original_comfy = server.comfy

    def comfy(cfg, path, payload=None, timeout=60):
        if path != "/free" or payload is None:
            return original_comfy(cfg, path, payload, timeout)
        # ComfyUI acknowledges this command with an empty HTTP 200.
        req = urllib.request.Request(cfg["comfy_url"].rstrip("/") + path,
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status not in (200, 204):
                raise RuntimeError(f"ComfyUI /free 返回 HTTP {response.status}")
            raw = response.read().strip()
            return json.loads(raw) if raw else {}

    server.comfy = comfy
    original_graph = server.image_graph
    original_check = server.check_image_wiring

    def route(cfg, prompt, w, h, refs, seed):
        im = cfg["image"]
        if im.get("engine") != "qwen":
            return image_graph(cfg,prompt,w,h,refs,seed)
        if not refs:
            raise ValueError("Qwen 编辑缺少首图")
        a = im["advanced"]
        def tag(m):
            n = int(m.group(1))
            if not 1 <= n <= len(refs):
                raise ValueError("提示词引用了不存在的图片")
            return f"<image{n}>" if len(refs)>1 else "图片"
        prompt = re.sub(r"(?:Picture\s+|<image)(\d+)>?", tag, prompt, flags=re.I)
        g = original_graph(cfg,prompt,w,h,refs,seed)
        g["ienc"]["inputs"]["negative_prompt"] = a["negative"]
        prepare_canvas(g,cfg,a,w,h,"ir1")
        g["isamp"]["inputs"].update(sampler_name=a["sampler"],scheduler=a["scheduler"],
            denoise=a["denoise"],latent_image=["inoisemask" if a["mask"] else "ie",0])
        error = original_check({"prompt":[None,None,g]},refs)
        if error:
            raise ValueError(error)
        return g

    def check(entry, refs):
        ran = (entry.get("prompt") or [None,None,{}])[2]
        if ran.get("ienc",{}).get("class_type")=="TextEncodeQwenImage21":
            return original_check(entry,refs)
        return check_image_wiring(entry,refs)

    generate = server.generate_image
    queue = server.queue_prompt
    lock = threading.Lock()
    last = None

    def image_refs(req, text):
        # The first tray image remains the canvas even when the prompt names picture 2 first.
        index = {item["id"]: item for item in server.library_index()}
        refs = []
        for entry in req.get("tray", []):
            item = index.get(entry["id"])
            if not item or item.get("kind") != "image" or not item.get("comfy_name"):
                raise ValueError("请从参考栏移除失效素材、视频和音频，再编辑图片。")
            refs.append(item)
        if len(refs) > MAX_REFS:
            raise ValueError("图片编辑最多支持 4 张参考图")

        def mention(m):
            n = int(m.group(2))
            if m.group(1).lower() not in ("图片", "圖片", "image") or not 1 <= n <= len(refs):
                raise ValueError(f"{m.group(0)} 没有对应的参考图")
            return f"Picture {n}"

        return server.MENTION_RE.sub(mention, text), refs

    def generate_image(cfg, req):
        a = options(req)
        cfg = dict(cfg, image=dict(cfg["image"], steps=a["steps"], edit_steps=a["steps"],
                                  cfg=a["cfg"], edit_cfg=a["cfg"], advanced=a))
        if a["base"] == "qwen":
            cfg["image"].update(engine="qwen",unet=Q_UNET,clip=Q_CLIP,vae=Q_VAE)
        return generate(cfg, req)

    def queue_with_release(cfg, wf):
        nonlocal last
        mode = wf["iu"]["inputs"]["unet_name"] if "iu" in wf and "isave" in wf else "h3"
        with lock:
            if last and mode != last:
                pending = server.comfy(cfg, "/queue")
                if not pending.get("queue_running") and not pending.get("queue_pending"):
                    server.comfy(cfg, "/free", {"unload_models": True, "free_memory": True})
            result = queue(cfg, wf)
            last = mode
            return result

    server.image_refs = image_refs
    server.image_graph = route
    server.generate_image = generate_image
    server.check_image_wiring = check
    server.queue_prompt = queue_with_release
    server._lite_moss = True
