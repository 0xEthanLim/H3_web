"""Read-only H3 Lite media delivery. Only preview copies are transcoded."""

import hashlib
import io
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import urllib.parse
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

MEDIA = {'.mp4': 'videos', '.webm': 'videos', '.mkv': 'videos', '.mov': 'videos', '.png': 'images',
         '.jpg': 'images', '.jpeg': 'images', '.webp': 'images'}


def _kind(path):
    if path.name.startswith('_') or path.stem.lower().endswith(('_part', '_src')):
        return None
    return MEDIA.get(path.suffix.lower())


def _ffmpeg_run(*args, **kwargs):
    with _FFMPEG_SLOTS:
        return subprocess.run(*args, **kwargs)


def _ffmpeg_exe():
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


@lru_cache(maxsize=128)
def _preview_image_bytes(path_str, size, mtime_ns):
    """生成轻量预览图（长边 <= 960px，WebP/JPEG），大幅降低隧道传输体积。"""
    from PIL import Image
    with Image.open(path_str) as im:
        im.thumbnail((960, 960), Image.Resampling.LANCZOS)
        if im.mode not in ('RGB', 'RGBA'):
            im = im.convert('RGB')
        buf = io.BytesIO()
        try:
            im.save(buf, format='WEBP', quality=82, method=4)
            return buf.getvalue(), 'image/webp'
        except Exception:
            if im.mode != 'RGB':
                im = im.convert('RGB')
            buf = io.BytesIO()
            im.save(buf, format='JPEG', quality=85, optimize=True)
            return buf.getvalue(), 'image/jpeg'


_PREVIEW_DIR = Path('/tmp/h3_lite_preview')
_PREVIEW_LOCKS = [threading.Lock() for _ in range(32)]
_FFMPEG_SLOTS = threading.BoundedSemaphore(2)
_PREVIEW_MAX_FILES = 80


def _preview_lock_for(key):
    return _PREVIEW_LOCKS[int(key, 16) % len(_PREVIEW_LOCKS)]


def _prune_video_previews():
    try:
        files = sorted(
            (p for p in _PREVIEW_DIR.glob('*.mp4') if not p.name.startswith(".") and p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old in files[_PREVIEW_MAX_FILES:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass


@lru_cache(maxsize=128)
def _poster_video_bytes(path_str, size, mtime_ns):
    """抽取视频首帧做轻量 JPEG 封面（宽度 <= 960px）。"""
    exe = _ffmpeg_exe()
    if not exe:
        raise RuntimeError('ffmpeg unavailable')
    for ts in ('0.1', '0'):
        res = _ffmpeg_run(
            [exe, '-y', '-loglevel', 'error', '-ss', ts, '-i', path_str,
             '-frames:v', '1', '-vf', "scale='min(960,iw)':-2",
             '-f', 'image2pipe', '-vcodec', 'mjpeg', '-q:v', '5', 'pipe:1'],
            capture_output=True, timeout=15)
        if res.returncode == 0 and res.stdout:
            return res.stdout, 'image/jpeg'
    raise RuntimeError('poster extraction failed')


def _preview_video_path(path, size, mtime_ns):
    """生成轻量 faststart 预览视频并缓存在 /tmp，失败返回原路径。"""
    if size <= 1_500_000 and path.suffix.lower() == '.mp4':
        return path  # 本来就很小，不必重编码
    exe = _ffmpeg_exe()
    if not exe:
        return path
    key = hashlib.sha1(f'{path}|{size}|{mtime_ns}'.encode('utf-8')).hexdigest()[:16]
    _PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    cached = _PREVIEW_DIR / f'{key}.mp4'
    if cached.is_file() and cached.stat().st_size > 0:
        return cached
    with _preview_lock_for(key):
        if cached.is_file() and cached.stat().st_size > 0:
            return cached
        tmp = _PREVIEW_DIR / f'.{key}.{uuid4().hex}.tmp.mp4'
        try:
            res = _ffmpeg_run(
                [exe, '-y', '-loglevel', 'error', '-i', str(path),
                 '-map', '0:v:0', '-map', '0:a:0?',
                 '-vf', "scale='min(720,iw)':-2",
                 '-c:v', 'libx264', '-threads', '2', '-preset', 'ultrafast', '-crf', '28', '-pix_fmt', 'yuv420p',
                 '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', str(tmp)],
                capture_output=True, timeout=60)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                tmp.replace(cached)
                _prune_video_previews()
                return cached
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            tmp.unlink(missing_ok=True)
    return path


def send_media(handler, path):
    if not path:
        return handler.send_error(404, 'Media unavailable')
    qs = urllib.parse.parse_qs(urllib.parse.urlsplit(getattr(handler, 'path', '')).query)
    orig_name = path.name
    kind = _kind(path)
    if qs.get('poster') == ['1'] and kind == 'videos':
        try:
            st0 = path.stat()
            body, ctype = _poster_video_bytes(str(path), st0.st_size, st0.st_mtime_ns)
            handler.send_response(200)
            handler.send_header('Content-Type', ctype)
            handler.send_header('Cache-Control', 'private, max-age=3600')
            handler.send_header('Content-Length', str(len(body)))
            handler.end_headers()
            if handler.command != 'HEAD':
                handler.wfile.write(body)
            return
        except Exception:
            return handler.send_error(404, 'Poster unavailable')
    if qs.get('download') == ['1']:
        qs.pop('preview', None)
    if qs.get('preview') == ['1'] and kind == 'videos':
        try:
            st0 = path.stat()
            path = _preview_video_path(path, st0.st_size, st0.st_mtime_ns)
        except OSError:
            pass
    try:
        stream = path.open('rb')
    except FileNotFoundError:
        stream = None
    if stream is None:
        return handler.send_error(404, 'Media unavailable')
    with stream:
        st = os.fstat(stream.fileno())
        size = st.st_size
        if qs.get('preview') == ['1'] and kind == 'images' and not handler.headers.get('Range'):
            try:
                body, ctype = _preview_image_bytes(str(path), size, st.st_mtime_ns)
                handler.send_response(200)
                handler.send_header('Content-Type', ctype)
                handler.send_header('Cache-Control', 'private, max-age=3600')
                handler.send_header('Content-Length', str(len(body)))
                handler.end_headers()
                if handler.command != 'HEAD':
                    handler.wfile.write(body)
                return
            except Exception:
                pass  # 预览压缩失败时无缝回退发原图
        raw = handler.headers.get('Range')
        start, end = 0, size - 1
        if raw:
            match = re.fullmatch(r'bytes=([0-9]{0,20})-([0-9]{0,20})', raw.strip())
            if match and match[1]:
                start = int(match[1])
                end = min(end, int(match[2])) if match[2] else end
            elif match and match[2] and int(match[2]):
                start = max(0, size - int(match[2]))
            else:
                end = -1
            if start > end:
                handler.send_response(416)
                handler.send_header('Content-Range', f'bytes */{size}')
                handler.send_header('Content-Length', '0')
                return handler.end_headers()
        remaining = end - start + 1
        handler.send_response(206 if raw else 200)
        handler.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        handler.send_header('Accept-Ranges', 'bytes')
        handler.send_header('Cache-Control', 'private, max-age=3600')
        if qs.get('download') == ['1']:
            safe_ascii = re.sub(r'[^A-Za-z0-9._-]+', '_', orig_name) or 'output.mp4'
            handler.send_header('Content-Disposition', f'attachment; filename="{safe_ascii}"')
        handler.send_header('Content-Length', str(remaining))
        if raw:
            handler.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        handler.end_headers()
        if handler.command == 'HEAD':
            return
        stream.seek(start)
        try:
            while remaining:
                block = stream.read(min(remaining, 128 * 1024))
                if not block:
                    break
                handler.wfile.write(block)
                remaining -= len(block)
        except (BrokenPipeError, ConnectionResetError):
            pass  # Browser changed tabs or requested a different video offset.
