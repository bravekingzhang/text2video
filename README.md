# Text2Video 3.1 · Video Markdown

一份可以读、可以运行、可以提交到 Git 的视频源文件。改一句字幕，保留其余镜头。你可以用文本编辑器、Python 或 AI 来改同一份作品。

![用 2023 年的示例原文渲染的骑车短片，加速预览](docs/ride.webp)

[上学路上的彩虹](examples/ride.video.md) · [技术讲解](examples/code.video.md) · [用 Python 写片](examples/program.py) · [语法与接口](docs/guide.md)

## 五分钟跑通第一个工程

需要 Python 3.10+、FFmpeg（含 libx264、AAC、ffprobe）和中文字体。macOS 可用 `brew install ffmpeg`，Debian / Ubuntu 可用 `sudo apt install ffmpeg fonts-noto-cjk python3-venv`。自定义字体可通过 `VIDEOMD_FONT` 指定 TTF 或 OTF 的绝对路径。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
videomd studio movie.video.md
```

访问 [127.0.0.1:5001](http://127.0.0.1:5001)。第一次启动会创建骑车示例。点击时间线定位源码，拖动进度条看单帧，点击试播生成 360p 视频。导出先检查字幕、素材和配音长度，可定位到有问题的源文件行，再生成 MP4、SRT 和渲染报告。工作台在本机运行，两个示例无需模型、GPU 或 API Key。

在 Windows PowerShell 中用 `.venv\Scripts\Activate.ps1` 激活环境。也可直接安装 `pip install -r requirements.txt` 后执行 `python app.py`，所有 `videomd` 命令均可写成 `python -m videomd`。

## 从一份文本开始

将以下内容保存为 `hello.video.md`。

```markdown
# 下雨以后
@aspect 16:9
@music dawn

## 上学 {#bike}
@duration 4s
@visual ride
@motion close

> 我骑着自行车去学校。

## 天晴 {#sky}
@duration 4s
@visual ride
@motion rainbow

> 拐过弯，天边挂着一道彩虹。
```

```bash
videomd check hello.video.md --height 720
videomd compile hello.video.md > film.json
videomd render hello.video.md -o hello.mp4
```

把第二个镜头改成 6 秒，重新执行最后一行。打开 `hello.render.json`，在 `reused` 中会看到 `bike`。镜头复用只针对画面，声音和最终封装会重新计算。

## 三种创作方式

| 用途 | 命令 |
| --- | --- |
| 纯文本快速分段 | `videomd draft story.txt > story.video.md` |
| 编写动态图表 | `python examples/program.py > chart.video.md` |
| 让模型生成一份可审查的补丁 | `videomd ai movie.video.md "把 bike 延长到 6 秒" --save-patch changes.json` |
| 将 JSON 重新生成 Markdown | `videomd format film.json > roundtrip.video.md` |
| 按镜头 ID 应用修改 | `videomd patch movie.video.md changes.json --apply` |
| 连接 Coding Agent | `pip install -e '.[agent]'` 后启动 `videomd mcp` |
| 桌面窗口（可选） | `pip install -e '.[desktop]'` 后启动 `videomd studio movie.video.md --desktop` |

先审查模型返回的差异和预计受影响的镜头，再应用同一份 JSON 补丁；应用不会再次调用模型。工作台可并排比较修改前后的镜头中间帧。模型只在显式操作时调用。配音、生成图片和自然语言修改需要另行配置，详见[使用手册](docs/guide.md)。默认的 `draft` 为本地分段和标题卡，示例中的骑车动画是手写的程序化场景。

## Docker

```bash
mkdir -p workspace
VIDEOMD_UID=$(id -u) VIDEOMD_GID=$(id -g) docker compose up --build
```

工程写入宿主机的 `workspace/`，仅发布到本机 5001 端口。默认镜像只包含离线功能。工作台面向本机单用户，没有公网账户和访问控制，请勿暴露公网。

## 迁移与开发

v3 改用 Markdown 工程和分镜时间线，原 Flask `/convert` 接口没有迁移到新服务。历史代码和样片保留在仓库中。原入口为 [legacy_app.py](legacy_app.py)，依赖见 [requirements-legacy.txt](requirements-legacy.txt)，旧接口与模型的可用性未保证。[旧版说明](docs/legacy.md)仅作存档。

```bash
python -m unittest discover -s tests -v
```

当前支持按镜头切换、内置动态图形、本地图片和视频、单镜头配音、全片配乐。没有内置通用文生视频模型、自动角色一致性、云渲染或模板交易。欢迎基于可复现的最小 Markdown 工程提交问题。

MIT · [License](LICENSE)
