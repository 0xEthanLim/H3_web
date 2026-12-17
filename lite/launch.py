"""Launch from the upstream toybox directory. Keep its models, workflow and job format."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from media_graph import send_media

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))
import server as upstream

if os.environ.get("H3_LITE_QWEN") == "1":
    from qwen_graph import install
    install(upstream)

MESSAGES = json.loads((HERE / "zh_cn.json").read_text(encoding="utf-8"))
PAGES = {"/": "index.html", "/static/index.html": "index.html",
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
    item = job.get(kind)
    if kind == "full_video":
        if item != job_id + "_full.mp4":
            return None
        root, folder, name = upstream.OUTPUTS, "", item
    else:
        if not isinstance(item, dict) or item.get("type", "output") != "output":
            return None
        root = upstream.DATA / "output"
        folder, name = item.get("subfolder", ""), item.get("filename")
    if folder not in ("", "H3Toybox") or not isinstance(name, str) or not name:
        return None
    if "/" in name or "\\" in name or "\x00" in name:
        return None
    path = (root / folder / name).resolve()
    extensions = upstream.IMAGE_EXT if kind == "image" else upstream.VIDEO_EXT
    if root.resolve() in path.parents and path.suffix.lower() in extensions and path.is_file():
        return path
    return None


class LiteHandler(upstream.Handler):
    def send_json(self, data, code=200):
        if isinstance(data, dict):
            data = display_fields(data)
            if "skills" in data:
                data["skills"] = [dict(s, title=translate(s["title"])) for s in data["skills"]]
        elif isinstance(data, list) and urlsplit(self.path).path in ("/api/jobs", "/api/agent/runs"):
            data = [display_fields(item) for item in data]
        return super().send_json(data, code)

    def do_GET(self):
        url = urlsplit(self.path)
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
        print("H3 Toybox Lite 已启动", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
