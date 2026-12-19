"""Serial Lite submissions. Only the worker hands new jobs to ComfyUI."""
import copy
import json
import random
import re
import shutil
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path

import storage_graph


ACTIVE_JOBS = ("queued", "running")


class Studio:
    def __init__(self, server):
        self.s = server
        self.path = server.DATA / 'queue.json'
        self.cv = threading.Condition()
        self.data = server.load_json(self.path, dict(items=[], receipts=[]))
        self.notice = ""
        self.batch = None
        for t in self.data["items"]:
            if t["state"] == "starting" or (t["state"] == "running" and not t.get("job")):
                t.update(state="failed", error="服务曾重启，请核对生成记录后再重试。")
            # A previous worker's acknowledgement cannot confirm a new stop request.
            t.pop("sent", None)

    def save(self):
        self.s.save_json(self.path, self.data)
        if self.batch is not None:
            self.batch.record(self.data["items"])
        self.cv.notify_all()

    def submit(self, body):
        req = body["request"]
        key = body["key"]
        if not re.fullmatch(r'[a-zA-Z0-9_-]{8,80}', key):
            raise ValueError("提交编号无效")
        if key in self.data["receipts"]:
            return {"duplicate": True}
        n, strategy = body["count"], body["strategy"]
        if n not in (1, 2, 4, 8) or strategy not in ("random", "fixed", "increment"):
            raise ValueError("批次数量或种子模式无效")
        if req.get("mode") not in ("image","frames","ref","text") or not req.get("prompt","").strip():
            raise ValueError("请选择生成模式并填写提示词")
        if req["mode"] == "image":
            self.s.image_refs(req, req["prompt"])
            from moss_graph import options
            req["advanced"] = options(req)
            if req["advanced"]["base"] in ("sft","pair") and not self.s.load_config()["image"].get("sft_ready"):
                raise ValueError("请在新版②勾选 INSTALL_SFT 并运行②③")
        pair = req["mode"] == "image" and req["advanced"]["base"] == "pair"
        if pair and n != 1:
            raise ValueError("同种子对照请将批次数量设为 1，每次生成两张")
        seed = req.get("seed")
        seed = random.randrange(2**48) if seed in (-1, None, "") else int(seed)
        if not 0 <= seed <= 2**53 - n:
            raise ValueError("种子超出范围")
        items = self.data["items"]
        if len(items) + n + int(pair) > 128:
            raise ValueError("队列已满，请先清理失败任务")
        for i in range(n):
            value = random.randrange(2**48) if strategy == "random" else seed + (i if strategy == "increment" else 0)
            for base in (("dirty","sft") if pair else (None,)):
                task = dict(req,seed=value)
                if pair:
                    task["advanced"] = dict(req["advanced"],base=base)
                items.append(dict(id=uuid.uuid4().hex, state="waiting", request=task))
        self.data["receipts"] = (self.data["receipts"] + [key])[-512:]
        self.save()
        return {"accepted": n + int(pair)}

    def action(self, action, b):
        s = self.s
        if action == "star":
            with s.lock:
                jobs = s.load_json(s.JOBS_PATH, [])
                for job in jobs:
                    if job["id"] in b["ids"]:
                        job["favorite"] = bool(b["value"])
                s.save_json(s.JOBS_PATH, jobs)
            return {"ok": True}
        if action == "stop_job":
            return self.stop_unmanaged(b["id"])
        with self.cv:
            if action == "draft":
                s.save_json(s.DATA / "draft.json", b["draft"])
                return {"ok": True}
            if action == "submit":
                old = copy.deepcopy(self.data)
                try:
                    return self.submit(b)
                except Exception:
                    self.data = old
                    raise
            items = self.data["items"]
            t = next((t for t in items if t["id"] == b["id"]), None)
            # A waiting task can start between the last poll and a tap on Cancel.
            if action in ("stop", "cancel") and t and t["state"] in ("starting", "running"):
                t.setdefault("stop", time.time())
                t.pop("error", None)
                self.save()
                return {"ok": True}
            if not t or t["state"] not in ("waiting", "failed"):
                raise ValueError("任务已开始或已移出队列")
            if action in ("cancel", "stop"):
                items.remove(t)
            elif action == "retry" and t["state"] == "failed":
                items.remove(t)
                items.append(dict(id=t["id"],state="waiting",request=t["request"]))
            elif action in ("up","down") and t["state"] == "waiting":
                waiting = [i for i,v in enumerate(items) if v["state"] == "waiting"]
                i = items.index(t)
                pos = waiting.index(i) + (-1 if action == "up" else 1)
                if 0 <= pos < len(waiting):
                    j = waiting[pos]
                    items[i],items[j] = items[j],items[i]
            else:
                raise ValueError("操作无效")
            self.save()
            return {"ok": True}

    def snapshot(self):
        with self.cv:
            return {"notice": self.notice, "items": [dict(id=t["id"],state=t["state"],
                base=(t["request"].get("advanced") or {}).get("base"),
                prompt=t["request"]["prompt"][:60], seed=t["request"]["seed"], mode=t["request"]["mode"],
                stopping=bool(t.get("stop")), job=t.get("job"), error=t.get("error","")) for t in self.data["items"]]}

    def stop_target(self, cfg, pid):
        queue = self.s.comfy(cfg, "/queue", timeout=10)
        if any(row[1] == pid for row in queue["queue_running"]):
            return "/interrupt", {"prompt_id": pid}
        if any(row[1] == pid for row in queue["queue_pending"]):
            return "/queue", {"delete": [pid]}
        return None, None

    @staticmethod
    def send_stop(cfg, path, body):
        # ComfyUI acknowledges control requests with an empty body.
        req = urllib.request.Request(cfg["comfy_url"].rstrip("/") + path,
            data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=10) as response:
            if response.status not in (200, 204):
                raise RuntimeError(f"ComfyUI {path} HTTP {response.status}")

    @staticmethod
    def interrupted(entry):
        return entry and any(event[0] == "execution_interrupted"
                             for event in entry["status"].get("messages", []))

    def retire_jobs(self, cfg, ids, cancelled=False):
        """Recheck engine state under the same lock as upstream result collection."""
        s = self.s
        with s.REFRESH_LOCK:
            queue = s.comfy(cfg, "/queue", timeout=10)
            present = {row[1] for name in ("queue_running", "queue_pending") for row in queue[name]}
            retired = set()
            for pid in ids - present:
                entry = s.history_entry(cfg, pid)
                if not entry or self.interrupted(entry):
                    retired.add(pid)
            if retired:
                with s.lock:
                    jobs = s.load_json(s.JOBS_PATH, [])
                    statuses = ACTIVE_JOBS + (("error",) if cancelled else ())
                    changed = [job for job in jobs if job["id"] in retired and job["status"] in statuses]
                    for job in changed:
                        job.update(status="interrupted", finished=time.time(), error="")
                    if changed:
                        s.save_json(s.JOBS_PATH, jobs)
            return retired

    def refresh_jobs(self, cfg):
        s = self.s
        # Recently accepted prompts get a short grace period for state propagation.
        ids = {j["id"] for j in s.load_json(s.JOBS_PATH, []) if
               j["status"] in ACTIVE_JOBS and time.time() - j["created"] >= 15}
        if ids:
            self.retire_jobs(cfg, ids)
        return s.refresh_jobs(cfg)

    def stop_unmanaged(self, pid):
        s = self.s
        with self.cv:
            task = next((t for t in self.data["items"] if t.get("job") == pid and t["state"] == "running"), None)
            if task:
                return self.action("stop", {"id": task["id"]})
        with s.lock:
            if not any(j["id"] == pid and j["status"] in ACTIVE_JOBS for j in s.load_json(s.JOBS_PATH, [])):
                raise ValueError("任务已退出队列，请刷新任务页。")
        cfg = s.load_config()
        path, body = self.stop_target(cfg, pid)
        if path:
            self.send_stop(cfg, path, body)
        if path == "/queue":
            # A pending prompt may move to running during deletion.
            next_path, next_body = self.stop_target(cfg, pid)
            if next_path == "/interrupt":
                self.send_stop(cfg, next_path, next_body)
        self.retire_jobs(cfg, {pid}, cancelled=True)
        return {"ok": True}

    def stop_job(self, cfg, t):
        pid = t["job"]
        path, body = self.stop_target(cfg, pid)
        if not path:
            if pid not in self.retire_jobs(cfg, {pid}, cancelled=True):
                return False
            with self.cv:
                self.data["items"].remove(t)
                self.save()
            return True
        if t.get("sent") != path:
            self.send_stop(cfg, path, body)
            t.update(sent=path, stop=time.time())
        elif time.time() - t["stop"] > 45:
            raise RuntimeError("ComfyUI 尚未确认停止，请重试")
        time.sleep(1)
        return True

    def run(self):
        while True:
            try:
                self.step()
                self.notice = ""
            except Exception as exc:
                self.notice = "队列暂时无法同步，正在重试 · " + str(exc)[:150]
                time.sleep(4)

    def step(self):
        s = self.s
        with self.cv:
            tasks = self.data["items"]
            t = next((x for x in tasks if x["state"] != "failed"), None)
            if not t:
                self.cv.wait(15)
                return
            if t["state"] == "starting":
                t.update(state="failed",error="无法确认提交结果，请核对历史后重试")
                self.save()
                return
        cfg = s.load_config()
        if t["state"] == "running":
            if t.get("stop"):
                try:
                    if self.stop_job(cfg, t):
                        return
                except Exception as exc:
                    with self.cv:
                        t.pop("stop", None)
                        t.pop("sent", None)
                        t["error"] = "停止未确认 · " + str(exc)[:150]
                        self.save()
                    return
            job = next((j for j in self.refresh_jobs(cfg) if j["id"] == t["job"]), None)
            if job and job["status"] not in ("done","error","interrupted"):
                time.sleep(2)
                return
            with self.cv:
                if job and job["status"] == "error":
                    t.update(state="failed",error=job.get("error") or "生成失败")
                else:
                    tasks.remove(t)
                self.save()
            return
        q = s.comfy(cfg, "/queue")
        if q.get("queue_running") or q.get("queue_pending"):
            time.sleep(2)
            return
        with self.cv:
            if t is not next((x for x in tasks if x["state"] == "waiting"),None):
                return
            t["state"] = "starting"
            self.save()
        req = t["request"]
        try:
            generate = s.generate_image if req["mode"] == "image" else s.generate
            job = generate(cfg,copy.deepcopy(req))
        except Exception as exc:
            with self.cv:
                t.update(state="failed",error=str(exc)[:500])
                self.save()
            return
        with self.cv:
            t.update(state="running",job=job["id"])
            self.save()
        with s.lock:
            jobs = s.load_json(s.JOBS_PATH, [])
            for j in jobs:
                if j["id"] == job["id"]:
                    j["advanced"] = req.get("advanced")
                    j["studio_id"] = t["id"]
                    j["rewritten"] = bool(req.get("final_prompt"))
            s.save_json(s.JOBS_PATH, jobs)

    def archive(self, handler, ids):
        if not 1 <= len(ids) <= 100:
            raise ValueError("一次可打包 1 到 100 个作品")
        jobs = self.s.load_json(self.s.JOBS_PATH, [])
        paths = []
        for j in jobs:
            if j["id"] in ids and j["status"] == "done":
                for k in storage_graph.KINDS:
                    if j.get(k):
                        p = storage_graph.resolve(self.s,j,k)
                        if not p or not p.is_file():
                            raise ValueError("作品文件缺失，请重新选择")
                        paths.append(p)
        if not paths or sum(p.stat().st_size for p in paths) + 10485760 > shutil.disk_usage(tempfile.gettempdir()).free:
            raise ValueError("没有可下载文件或临时磁盘空间不足")
        with tempfile.TemporaryFile() as tmp:
            with zipfile.ZipFile(tmp,"w") as z:
                for i,p in enumerate(paths):
                    z.write(p,f"{i+1:03}_{p.name}")
            handler.send_response(200)
            handler.send_header("Content-Type","application/zip")
            handler.send_header("Content-Disposition",'attachment; filename="H3-works.zip"')
            handler.send_header("Content-Length",str(tmp.tell()))
            handler.end_headers()
            tmp.seek(0)
            shutil.copyfileobj(tmp,handler.wfile)

    def compare(self, job_id):
        from PIL import Image, ImageOps, ImageChops, ImageStat
        s = self.s
        job = next((j for j in s.load_json(s.JOBS_PATH,[]) if j["id"] == job_id),None)
        if not job or not job.get("refs"):
            raise ValueError("此作品没有底图")
        ref = next((a for a in s.library_index() if a.get("comfy_name")==job["refs"][0]),None)
        if not ref:
            raise ValueError("底图已从素材库移除")
        path = (s.LIBRARY / ref["file"]).resolve()
        if s.LIBRARY.resolve() not in path.parents or path.suffix.lower() not in s.IMAGE_EXT:
            raise ValueError("底图路径无效")
        with Image.open(path) as a, Image.open(storage_graph.resolve(s,job,"image")) as b:
            def small(im):
                return ImageOps.exif_transpose(im).convert("RGB").resize((256,256))
            diff = sum(ImageStat.Stat(ImageChops.difference(small(a),small(b))).mean)/3
        return dict(file=ref["file"],difference=round(diff/255*100,2))
