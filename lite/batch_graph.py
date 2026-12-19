"""Track Studio work through completion and give the notebook an exclusive Drive sync window."""
from contextlib import contextmanager
from functools import wraps
from stat import S_ISREG
from threading import Condition

import storage_graph


class DriveBatch:
    def __init__(self, studio):
        self.studio = studio
        self.server = studio.s
        self.gate = Condition()
        self.active = 0
        self.items = None
        self.result = None
        self.synced = False
        # A fresh Toybox process cannot finish a join or Agent run left by an old process.
        self.old_joins = {j["id"] for j in self.server.load_json(self.server.JOBS_PATH, [])
                          if j["status"] == "joining"}
        self.old_runs = {r["id"]: r["status"] for r in self.server.agent_runs()}

    @contextmanager
    def request(self, worker=False):
        with self.gate:
            if worker:
                self.gate.wait_for(lambda: self.result is None)
            allowed = self.result is None
            self.active += int(allowed)
        try:
            yield allowed
        finally:
            with self.gate:
                self.active -= int(allowed)

    def worker(self, run):
        @wraps(run)
        def tracked(*args, **kwargs):
            with self.request(worker=True):
                return run(*args, **kwargs)
        return tracked

    def record(self, items):
        # Studio calls this while holding its condition, after writing the queue.
        if self.items is not None:
            for task in items:
                if task["state"] != "failed" or task["id"] in self.items:
                    self.items[task["id"]] = task["state"], task.get("job")

    def command(self, action):
        with self.gate, self.studio.cv:
            if action == "ping":
                return {"ok": True}
            if action == "synced":
                self.synced = True
                return {"ok": True}
            if action == "arm" and self.result is not None and not self.synced:
                return {"resume_sync": True}
            if action == "arm" and self.items is not None and self.result is None:
                return {"resume_sync": False}
            if action in ("arm", "release"):
                self.items = {} if action == "arm" else None
                self.result = None
                self.synced = False
                self.record(self.studio.data["items"])
                self.gate.notify_all()
                return {"resume_sync": False}
            if action != "poll" or self.items is None:
                raise ValueError("③ 尚未开始等待批次。")
            if self.result is not None:
                return self.result
            pending = sum(t["state"] != "failed" for t in self.studio.data["items"])
            progress = {"accepted": len(self.items), "pending": pending}
            if not self.items or pending or self.active:
                return progress

            s = self.server
            cfg = s.load_config()
            queue = s.comfy(cfg, "/queue", timeout=5)
            if queue["queue_running"] or queue["queue_pending"]:
                return progress
            jobs = s.refresh_jobs(cfg)
            if (any(j["status"] == "joining" and j["id"] not in self.old_joins for j in jobs)
                    or any(r["status"] in ("queued", "planning", "generating")
                           and r["status"] != self.old_runs.get(r["id"]) for r in s.agent_runs())):
                return progress

            self.studio.save()
            self.result = self.verify_outputs({j["id"]: j for j in jobs})
            return self.result

    def verify_outputs(self, jobs):
        result = {"ready": True, "done": 0, "files": 0, "failed": [], "cancelled": 0}
        for task_id, (state, job_id) in self.items.items():
            job = jobs.get(job_id, {})
            if (state == "waiting" and job_id is None) or job.get("status") == "interrupted":
                result["cancelled"] += 1
                continue
            if state == "failed" or job.get("status") != "done":
                result["failed"].append(f"{task_id[:8]} 生成失败或缺少任务记录")
                continue
            kinds = ("image",) if job.get("mode") == "image" else ("video",)
            if job.get("extend") or job.get("full_video"):
                kinds += ("full_video",)
            missing = []
            for kind in kinds:
                path = storage_graph.resolve(self.server, job, kind)
                try:
                    info = path.stat() if path else None
                except FileNotFoundError:
                    info = None
                if info and S_ISREG(info.st_mode) and info.st_size > 0:
                    result["files"] += 1
                else:
                    missing.append({"image": "图片", "video": "视频", "full_video": "延伸成片"}[kind])
            if missing:
                result["failed"].append(f"{task_id[:8]} 缺少有效成品：{'、'.join(missing)}")
            else:
                result["done"] += 1
        return result
