import torch, shutil, subprocess, sys, os
from pathlib import Path
if not torch.cuda.is_available():
    raise RuntimeError('未检测到 GPU，请在「运行时 → 更改运行时类型」中选择 L4 GPU，再运行本格。')
cap = torch.cuda.get_device_capability(0)
drv = subprocess.run(['nvidia-smi', '--query-gpu=driver_version', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip()
print('GPU:', torch.cuda.get_device_name(0), '| capability', cap, '| VRAM', round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1), 'GiB')
print('驱动版本', drv, '| 可用磁盘', round(shutil.disk_usage('/content').free / 2**30, 1), 'GiB')
if cap < (8, 0):
    raise RuntimeError(f'这张显卡的计算能力为 {cap}，不满足当前 int8 模型的要求。安装尚未开始，请换用 L4 或 A100 后重试。')
if int(drv.split('.')[0]) < 580:
    raise RuntimeError(f'当前驱动 {drv} 不支持 CUDA 13，需要 580 或更高版本。安装尚未开始，请换用其他 L4 运行环境。')
if not Path('/content/ComfyUI/main.py').exists() and shutil.disk_usage('/content').free < 72 * 2**30:
    raise RuntimeError('可用磁盘空间不足 72 GiB，请释放空间或更换运行环境。')
print('✅ 环境检查通过，开始安装')
try:
    from google.colab import userdata
    os.environ['HF_TOKEN'] = userdata.get('HF_TOKEN'); print('已读取 HF_TOKEN')
except Exception:
    print('未读取到 HF_TOKEN，将匿名下载（可能受到限速）')

def clone(url, dest):
    if not Path(dest).exists():
        subprocess.run(['git', 'clone', '--depth', '1', url, str(dest)], check=True)
    else:
        subprocess.run(['git', '-C', str(dest), 'pull', '--ff-only'], check=False)

COMFY = Path('/content/ComfyUI')
clone('https://github.com/Comfy-Org/ComfyUI.git', COMFY)
if not (torch.version.cuda or '').startswith('13'):
    print('正在安装 CUDA 13 版 PyTorch（用于 int8 ConvRot 权重）…')
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'torch', 'torchvision', 'torchaudio',
                    '--index-url', 'https://download.pytorch.org/whl/cu130'], check=True)
subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '-r', str(COMFY / 'requirements.txt'), 'huggingface_hub', 'hf_xet'], check=True)
# 工作流需要的三个节点组（均不修改 PyTorch）
NODES = {
    'minimax-h3-audio-t8': 'https://github.com/T8mars/comfyui-minimax-h3-audio-T8',        # 语义桥 Semantic Bridge
    'comfyui-SelfLift': 'https://github.com/facok/comfyui-SelfLift',                      # 低分辨率 → 潜空间放大 → 高分辨率
    'ComfyUI-H3-Motion-Context': 'https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context',  # 视频延伸（气锁）
}
for name, url in NODES.items():
    clone(url, COMFY / 'custom_nodes' / name)
# 导演 Skill 只需读取文本，放在 custom_nodes 外，不加载其中的节点。
clone('https://github.com/T8mars/comfyui-minimax-h3-prompt-enhancer-T8', '/content/t8-enhancer')
# H3 Toybox 主程序
clone('https://github.com/dseditor/minimax-h3-colab.git', '/content/minimax-h3-colab')
APP = Path('/content/minimax-h3-colab/toybox')
_backend = (APP / 'server.py').read_text(encoding='utf8')
if not all(k in _backend for k in ('def image_graph(','def check_image_wiring(','def queue_prompt(')):
    print('⚠ 当前上游版本缺少图片接口，请在②取消 INSTALL_IMAGE 以使用视频。')
print('ffmpeg:', shutil.which('ffmpeg') or '未找到（无法延伸视频）')
out = subprocess.run([sys.executable, '-c', 'import torch;print(torch.__version__, torch.version.cuda, torch.cuda.is_available())'],
                     capture_output=True, text=True)
print('ComfyUI 使用的 PyTorch 版本', out.stdout.strip(), out.stderr[-300:])
print('✅ 安装完成')
