"""Keep Lite media, input assets and private state separate on Drive and local disk."""
from uuid import uuid4

WORKS = "01_作品"
LIBRARY = "02_素材库"
SYSTEM = "99_系统"
FULL = "延伸成片"
KINDS = ("image", "video", "full_video")


def organize(root):
    """Rename within one mount. Keep existing Comfy subfolder descriptors valid on disk."""
    works, state = root / WORKS, root / SYSTEM
    moves = [(root / "output", works), (root / "outputs", works / FULL),
             (root / "library", root / LIBRARY)]
    moves.extend((root / name, state / name) for name in
                 ("jobs.json", "agent_runs.json", "stats.json", "config.json", "secrets.json"))
    for src, dst in moves:
        if src.is_symlink() or dst.is_symlink() or state.is_symlink():
            raise RuntimeError("云盘目录存在符号链接，已停止整理。")
        if src.exists() and dst.exists():
            raise RuntimeError(f"新旧目录存在同名内容，未覆盖。请检查 {src} 和 {dst}")
    if (root / "output" / FULL).exists() and (root / "outputs").exists():
        raise RuntimeError("旧目录内已有同名延伸成片目录，已停止整理。")
    for src, dst in moves:
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
    for folder in (works / "图片", works / "视频", works / FULL, root / LIBRARY, state):
        folder.mkdir(parents=True, exist_ok=True)


def install(server):
    root = server.DATA.parent
    server.LIBRARY = root / LIBRARY
    server.FOLDERS_PATH = server.LIBRARY / "folders.json"
    server.OUTPUTS = root / WORKS / FULL
    queue = server.queue_prompt

    def route(cfg, graph):
        for key, kind, folder, prefix in (("isave", "SaveImage", "图片", "img"), ("sv", "SaveVideo", "视频", "h3t")):
            save = graph.get(key, {})
            if save.get("class_type") == kind:
                save["inputs"]["filename_prefix"] = f"{folder}/{prefix}_{uuid4().hex[:12]}"
        return queue(cfg, graph)

    server.queue_prompt = route


def resolve(server, job, kind):
    item = job.get(kind)
    if not item or kind not in KINDS:
        return None
    if kind == "full_video":
        if item != job["id"] + "_full.mp4":
            return None
        folder, name = FULL, item
    else:
        if not isinstance(item, dict) or item.get("type", "output") != "output":
            return None
        folder, name = item.get("subfolder", ""), item.get("filename")
        if folder not in ("", "H3Toybox", "图片" if kind == "image" else "视频"):
            return None
    if not isinstance(name, str) or not name or any(c in name for c in ("/", "\\", "\0", ":")):
        return None
    base = server.DATA.parent / WORKS
    path = base / folder / name
    if base.is_symlink() or path.parent.is_symlink() or path.is_symlink():
        return None
    if path.resolve().parent != base.resolve() / folder:
        return None
    extensions = server.IMAGE_EXT if kind == "image" else server.VIDEO_EXT
    return path if path.suffix.lower() in extensions else None


def delete_job(server, job_id):
    with server.REFRESH_LOCK, server.lock, server.AGENT_LOCK:
        jobs = server.load_json(server.JOBS_PATH, [])
        job = next((j for j in jobs if j["id"] == job_id), None)
        if not job:
            raise ValueError("记录已不存在，请刷新。")
        if job["status"] not in ("done", "error"):
            raise ValueError("任务仍在运行，请完成后再删除。")
        runs = server.agent_runs()
        for run in runs:
            if run.get("status") in ("planning", "queued", "generating") and any(
                    part.get("job") == job_id for part in run.get("segments", [])):
                raise ValueError("短片助手仍在使用此任务，请完成后再删除。")
        paths = {resolve(server, job, k) for k in KINDS if job.get(k)}
        if None in paths:
            raise ValueError("成品路径不符合规则，已保留文件和记录。")
        remaining = [j for j in jobs if j["id"] != job_id]
        shared = {resolve(server, j, k) for j in remaining for k in KINDS if j.get(k)}
        targets = paths - shared
        count = 0
        for path in targets:
            try:
                path.unlink()
                count += 1
            except FileNotFoundError:
                pass
        changed = False
        for run in runs:
            final = run.get("final") or {}
            if any(job.get(k) and job[k] == final.get(k) and resolve(server, job, k) in targets
                   for k in ("video", "full_video")):
                run["final"] = None
                changed = True
        if changed:
            server.save_json(server.AGENT_PATH, runs)
        server.save_json(server.JOBS_PATH, remaining)
        return {"ok": True, "removed": count, "shared": len(paths & shared)}
