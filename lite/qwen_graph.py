"""Ask ComfyUI to release idle models on image/video transitions."""
import threading


def install(server):
    queue = server.queue_prompt
    lock = threading.Lock()
    last = None

    def queue_with_release(cfg, wf):
        nonlocal last
        image = any(isinstance(node, dict) and node.get("class_type") == "TextEncodeQwenImage21"
                    for node in wf.values())
        mode = "image" if image else "h3"
        with lock:
            if last and mode != last:
                pending = server.comfy(cfg, "/queue")
                if not pending.get("queue_running") and not pending.get("queue_pending"):
                    server.comfy(cfg, "/free", {"unload_models": True, "free_memory": True})
            result = queue(cfg, wf)
            last = mode
            return result

    server.queue_prompt = queue_with_release
