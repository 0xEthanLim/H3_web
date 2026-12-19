"""Launch from the upstream toybox directory. Keep its models, workflow and job format."""
import hmac
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from batch_graph import DriveBatch
from media_graph import send_media
import storage_graph
import threading
from studio import Studio

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))
import server as upstream

if os.environ.get("H3_LITE_MOSS") == "1":
    from moss_graph import install
    install(upstream)

storage_graph.install(upstream)
studio = Studio(upstream)
batch = studio.batch = DriveBatch(studio)
upstream.agent_worker = batch.worker(upstream.agent_worker)
upstream.join_worker = batch.worker(upstream.join_worker)
BATCH_TOKEN = os.environ.get("H3_LITE_BATCH_TOKEN", "")
if os.environ.get("H3_LITE_WAIT_FOR_BATCH") == "1":
    batch.command("arm")

MESSAGES = json.loads((HERE / "zh_cn.json").read_text(encoding="utf-8"))
PAGES = {"/static/studio.js":"studio.js", "/static/studio.css":"studio.css","/": "index.html", "/static/index.html": "index.html",
         "/static/app.js": "app.js", "/static/style.css": "style.css"}


def translate(text):
    for old, new in MESSAGES.items():
        text = text.replace(old, new)
    return text


def display_fields(item):
    # Never translate prompts, model names, user inputs or saved configuration.
    if not isinstance(item, dict):
        return item
    result = item.copy()
    for key in ("error", "join_error"):
        if isinstance(result.get(key), str):
            result[key] = translate(result[key])
    if isinstance(result.get("log"), list):
        result["log"] = [[ts, translate(msg)] for ts, msg in result["log"]]
    return result


def media_path(job_id, kind):
    """Resolve only output descriptors written by the upstream job tracker."""
    if not job_id or kind not in ("video", "image", "full_video"):
        return None
    jobs = upstream.load_json(upstream.JOBS_PATH, [])
    job = next((j for j in jobs if j.get("id") == job_id), None)
    if not job or job.get("status") != "done":
        return None
    path = storage_graph.resolve(upstream, job, kind)
    return path if path and path.is_file() else None


class LiteHandler(upstream.Handler):
    def do_POST(self):
        path = urlsplit(self.path).path
        if path.startswith("/internal/drive-batch/"):
            token = self.headers.get("X-H3-Batch-Token", "").encode()
            if not BATCH_TOKEN or not hmac.compare_digest(token, BATCH_TOKEN.encode()):
                return self.send_error(404)
            try:
                return self.send_json(batch.command(path.rsplit("/", 1)[-1]))
            except (ValueError, KeyError, OSError) as exc:
                return self.send_json({"error": str(exc)}, 503)
        with batch.request() as allowed:
            if not allowed:
                return self.drive_sync_notice()
            return self.post(path)

    def drive_sync_notice(self):
        return self.send_json({"error": "本批次已收尾。等③同步结束后，重跑③可重新挂载 Drive 并继续。"}, 503)

    def post(self, path):
        if path.startswith("/api/studio/"):
            try:
                if self.headers.get_content_type() != "application/json" or int(self.headers.get("Content-Length",0)) > 1000000:
                    raise ValueError("请求格式或大小不正确")
                return self.send_json(studio.action(path.split("/")[-1],self.body_json()))
            except (ValueError,KeyError,TypeError,OSError,RuntimeError) as e:
                return self.send_json({"error":str(e)},400)
        if path != "/api/jobs/delete":
            return super().do_POST()
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("请从作品卡片确认删除。")
            body = self.body_json()
            if not isinstance(body, dict) or body.get("delete_files") is not True or not body.get("id"):
                raise ValueError("请刷新网页，再确认删除成品和记录。")
            result = storage_graph.delete_job(upstream, body["id"])
        except ValueError as exc:
            return self.send_json({"error": str(exc)}, 400)
        except OSError:
            return self.send_json({"error": "删除未完成，请检查云盘连接后重试。已删除的文件无需重复处理。"}, 500)
        return self.send_json(result)

    def send_json(self, data, code=200):
        if isinstance(data, dict):
            data = display_fields(data)
            if "skills" in data:
                data["skills"] = [dict(s, title=translate(s["title"])) for s in data["skills"]]
        elif isinstance(data, list) and urlsplit(self.path).path in ("/api/jobs", "/api/agent/runs"):
            data = [display_fields(item) for item in data]
        return super().send_json(data, code)

    def do_GET(self):
        with batch.request() as allowed:
            if not allowed:
                return self.drive_sync_notice()
            return self.get()

    def get(self):
        url = urlsplit(self.path)
        if url.path == "/api/jobs":
            try:
                return self.send_json(studio.refresh_jobs(upstream.load_config()))
            except (KeyError, ValueError, OSError) as e:
                return self.send_json({"error": str(e)}, 503)
        if url.path.startswith("/api/studio/"):
            try:
                query = parse_qs(url.query)
                if url.path.endswith("/queue"):
                    return self.send_json(studio.snapshot())
                if url.path.endswith("/compare"):
                    return self.send_json(studio.compare(query["id"][0]))
                if url.path.endswith("/draft"):
                    return self.send_json(upstream.load_json(upstream.DATA / "draft.json", {}))
                if url.path.endswith("/zip"):
                    return studio.archive(self, query.get("id",[]))
                return self.send_error(404)
            except (KeyError,ValueError,OSError,AttributeError) as e:
                return self.send_json({"error":str(e)},400)
        if url.path in PAGES:
            return self.send_file(HERE / "static" / PAGES[url.path])
        if url.path == "/api/jobs/media":
            params = parse_qs(url.query)
            path = media_path(params.get("id", [""])[0], params.get("kind", [""])[0])
            return send_media(self, path)
        return super().do_GET()

    def do_HEAD(self):
        if urlsplit(self.path).path == "/api/jobs/media":
            return self.do_GET()
        self.send_error(405)


def main():
    upstream.LIBRARY.mkdir(parents=True, exist_ok=True)
    upstream.OUTPUTS.mkdir(parents=True, exist_ok=True)
    upstream.restore_inputs(upstream.load_config())
    with upstream.ThreadingHTTPServer(("127.0.0.1", upstream.PORT), LiteHandler) as httpd:
        upstream.MONITOR.start()
        threading.Thread(target=studio.run,daemon=True).start()
        print("H3 Toybox Lite 已启动", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
