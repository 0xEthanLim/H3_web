# H3 Toybox · Colab

在 Colab 上生成有声视频、文生图和编辑图片。默认使用 **Lite**，推荐 L4 GPU。已有笔记本可以继续用，仓库提供运行代码和可选单元格。

[复制手机保活加载代码](#keepalive) · [Lite 运行代码](lite/) · [完整版运行代码](cells/)

## Lite 启动顺序

| 顺序 | 在 Colab 中操作 |
| --- | --- |
| ① 环境检查 | 选择 L4，首次安装前确认有 72 GiB 可用磁盘。 |
| ② 下载模型 | 只做视频时取消勾选 `INSTALL_IMAGE`。已有模型会自动复用。 |
| 可选 · 手机静音保活 | 在②和③之间插入代码格，复制下方[保活加载代码](#keepalive)并运行。若播放器显示 ▶，点一下开始循环播放。 |
| ③ 启动服务 | 电脑点击输出中的链接，手机扫描二维码。请勿公开链接、二维码或口令。 |

③ 默认等待整批任务完成，启动后请按输出提示在 10 分钟内提交任务。静音格放在③之前，方便先确认播放。它在浏览器里循环播放 1 秒静音，无法保证锁屏后持续连接或保留 GPU。任务完成后可暂停播放。

### 常用操作

- **找作品**　默认开启 `SAVE_TO_DRIVE` 和 `WAIT_FOR_BATCH`。等③提示同步成功，再到 `MyDrive/H3Toybox_Lite/01_作品` 查看。
- **继续生成**　批次同步完成、③结束后，重跑③。
- **更换网址**　勾选③的 `FORCE_NEW_URL` 后重跑。若有任务正在生成，先等待完成，避免中断。

## ① 环境检查加载代码

已有 Lite 笔记本时，将①整格替换一次。下次安装时运行即可。

```python
#@title ① 检查环境并安装 ComfyUI、节点和 H3 Toybox（GPU 或驱动不符合要求时停止安装）
from urllib.request import urlopen
_url = "https://raw.githubusercontent.com/0xEthanLim/H3_web/main/lite/cells/cell1.py"
with urlopen(_url, timeout=60) as _r:
    _data = _r.read()
exec(compile(_data, "lite/cells/cell1.py", "exec"), globals())
```

<a id="keepalive"></a>

## 手机保活加载代码

已有静音格时，整格替换一次即可。以后重跑这格就会从 main 加载 [keepalive.py](lite/optional/keepalive.py)。

```python
#@title 可选 · 手机静音保活（启动③前运行，若未自动播放请点 ▶）
from urllib.request import urlopen
_url = "https://raw.githubusercontent.com/0xEthanLim/H3_web/main/lite/optional/keepalive.py"
with urlopen(_url, timeout=30) as _r:
    _data = _r.read()
exec(compile(_data, "lite/optional/keepalive.py", "exec"), {})
```

## 代码位置

| 功能 | Lite | 完整版 |
| --- | --- | --- |
| 笔记本加载的脚本 | [① 安装](lite/cells/cell1.py) · [② 下载](lite/cells/cell2.py) · [③ 启动](lite/cells/cell3.py) | [① 至 ③](cells/) |
| 网页界面 | [工作台与作品库](lite/static/) | [界面与后端补丁](files/) |
| 任务与保存 | [批次](lite/batch_graph.py) · [Drive 同步](lite/colab.py) | [作品归档](files/archive_media.py) |
| 图片工作流 | [Dirty-Moss 与 Qwen](lite/moss_graph.py) | [MOSS](files/moss_graph.py) |

Lite ①②③和可选保活格运行时从本仓库 `main` 分支下载代码，使用笔记本中的参数。请保留原有单元格，避免直接用运行脚本覆盖它们。

完整版维护时，若上游更新了 `server.py`，请核对 [media_edits.json](files/media_edits.json) 中的补丁锚点。原始参考版本为 [44708d4](https://github.com/dseditor/minimax-h3-colab/commit/44708d4aa17e30fc8b56be375387ba2106936a9c)。
