# H3 Toybox · Colab

在 Colab 上生成有声视频、文生图和编辑图片。默认使用 **Lite**，推荐 L4 GPU。已有笔记本可以继续用，仓库提供运行代码。

[③ 手机静音保活](#keepalive) · [Lite 运行代码](lite/) · [完整版运行代码](cells/)

## Lite 启动顺序

| 顺序 | 在 Colab 中操作 |
| --- | --- |
| ① 环境检查 | 选择 L4，首次安装前确认有 72 GiB 可用磁盘。 |
| ② 下载模型 | 只做视频时取消勾选 `INSTALL_IMAGE`。已有模型会自动复用。 |
| ③ 启动服务 | 电脑点击输出中的链接，手机扫描二维码。请勿公开链接、二维码或口令。 |

③ 默认等待整批任务完成，启动后请按输出提示在 10 分钟内提交任务。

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

## ③ 手机静音保活

③ 从同一个 main 压缩包加载[静音播放器](lite/optional/keepalive.py)，默认开启。使用在线加载版③时，跳过原来的独立静音格即可。若显示 ▶，点一下开始播放。任务完成后可暂停。循环播放无法保证锁屏后保持连接或保留 GPU。

需要开关时，用下方代码替换③，取消勾选 `KEEPALIVE` 即可关闭。

```python
#@title ③ 启动 H3 Toybox · 电脑点击链接 · 手机扫码
#@markdown 批次等待会在作品同步到 Drive 后卸载云盘并结束本格。继续生成时重跑③。
TUNNEL = True  #@param {type:"boolean"}
KEEPALIVE = True  #@param {type:"boolean"}
SAVE_TO_DRIVE = True  #@param {type:"boolean"}
WAIT_FOR_BATCH = True  #@param {type:"boolean"}
SAVE_API_KEYS = False  #@param {type:"boolean"}
FORCE_NEW_URL = False  #@param {type:"boolean"}

import io, urllib.request, zipfile
_url = "https://codeload.github.com/0xEthanLim/H3_web/zip/refs/heads/main"
with urllib.request.urlopen(_url, timeout=60) as _r:
    _data = _r.read()
with zipfile.ZipFile(io.BytesIO(_data)) as _bundle:
    _entry = _bundle.namelist()[0].split("/")[0] + "/lite/cells/cell3.py"
    exec(compile(_bundle.read(_entry), _entry, "exec"), globals())
```

## 代码位置

| 功能 | Lite | 完整版 |
| --- | --- | --- |
| 笔记本加载的脚本 | [① 安装](lite/cells/cell1.py) · [② 下载](lite/cells/cell2.py) · [③ 启动](lite/cells/cell3.py) | [① 至 ③](cells/) |
| 网页界面 | [工作台与作品库](lite/static/) | [界面与后端补丁](files/) |
| 任务与保存 | [批次](lite/batch_graph.py) · [Drive 同步](lite/colab.py) | [作品归档](files/archive_media.py) |
| 图片工作流 | [Dirty-Moss 与 Qwen](lite/moss_graph.py) | [MOSS](files/moss_graph.py) |

Lite ①②③运行时从本仓库 `main` 分支下载代码，使用笔记本中的参数。请保留原有单元格，避免直接用运行脚本覆盖它们。

完整版维护时，若上游更新了 `server.py`，请核对 [media_edits.json](files/media_edits.json) 中的补丁锚点。原始参考版本为 [44708d4](https://github.com/dseditor/minimax-h3-colab/commit/44708d4aa17e30fc8b56be375387ba2106936a9c)。
