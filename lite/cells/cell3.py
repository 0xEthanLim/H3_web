"""Entry point for the Lite notebook. Stage one consistent GitHub snapshot."""
import hashlib
import json
from pathlib import Path
import runpy
import tempfile


def _load_lite(bundle):
    names = ("colab.py", "launch.py", "batch_graph.py", "moss_graph.py", "media_graph.py", "storage_graph.py", "studio.py", "static/studio.js", "static/studio.css", "authproxy.py",
             "tunnel.py", "zh_cn.json", "static/app.js", "static/index.html", "static/style.css")
    root = bundle.namelist()[0].split("/")[0]
    sources = {name: bundle.read(f"{root}/lite/{name}") for name in names}
    digest = hashlib.sha256()
    for name, data in sources.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
        if name.endswith(".json"):
            json.loads(data)
        digest.update(hashlib.sha256(data).digest())
    version = digest.hexdigest()
    folder = Path("/content/h3toybox_lite") / "runtime" / version
    if not folder.is_dir():
        folder.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
            stage = Path(tmp) / "lite"
            for name, data in sources.items():
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            stage.rename(folder)
    return runpy.run_path(str(folder / "colab.py")), version


if "MOSS" not in globals() or "INSTALL_IMAGE" not in globals() or bool(MOSS) != INSTALL_IMAGE:
    raise RuntimeError("请先替换并运行 Lite 的 Dirty-Moss 版②，再运行③。")
_lite_state = globals().get("_lite_state", {})
_lite, _version = _load_lite(_bundle)
if globals().get("KEEPALIVE", True):
    try:
        _audio_path = _bundle.namelist()[0].split("/")[0] + "/lite/optional/keepalive.py"
        print("手机静音保活 · 若未自动播放请点 ▶，任务完成后可暂停。")
        exec(compile(_bundle.read(_audio_path), _audio_path, "exec"), {})
    except Exception as exc:
        print(f"静音播放器加载失败，继续启动服务：{exc}")
_lite["start"](_lite_state, SAVE_TO_DRIVE, SAVE_API_KEYS, INSTALL_IMAGE, MOSS, _version, TUNNEL,
               force=globals().get("FORCE_NEW_URL", False), wait_for_batch=globals().get("WAIT_FOR_BATCH", False))
