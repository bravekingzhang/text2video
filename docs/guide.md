# Video Markdown 3 使用手册

## 工程是怎样运行的

`.video.md` 是 UTF-8 纯文本。文件使用一小组 Markdown 语法和单行指令。解析器不会运行文件里的 Python、HTML 或 shell。提交 Markdown 和引用的 `assets/` 到 Git。缓存和输出可重新生成，默认已忽略。

- 一级标题 `# 片名` 定义工程。全局指令放在第一个镜头之前。
- 每个二级标题 `## 名称 {#shot_id}` 开始一个镜头。ID 用英文字母开头，可含数字、下划线和连字符，最长 48 位。镜头移动后保持 ID 不变。
- 每个镜头写一条 `@duration 3.5s`。镜头按源码顺序排列，以帧为单位就近取整，恰好半帧时取偶数。SRT 和音频均从同一帧时间线计算。工程最多 200 个镜头、60 分钟。
- `> 文字` 是烧录字幕，也可作为在线配音文案。多行引用会用空格连接。字幕应控制在三行内。正文供渲染器使用，保留缩进或空行时请用三反引号代码块。

| 指令 | 作用 |
| --- | --- |
| `@aspect` | 全局。16:9、9:16 或 1:1，默认 16:9 |
| `@fps` | 全局。24、25 或 30，默认 24 |
| `@music` | 全局。off、dawn 或 assets/music.mp3，默认 off |
| `@duration` | 每镜头必填。0.5 至 120 秒 |
| `@visual` | title、code、bars、flow、ride、image 或 video |
| `@color` | 图形主题色，如 #ffb375 |
| `@source` | image 和 video 必填，例如 assets/river.mp4 |
| `@motion` | ride 使用 sky、close、rainbow、wide。静态图片用 still 关闭缓慢推近 |
| `@audio` | 旁白文件，如 assets/bike.wav。视频素材的原声默认静音 |
| `@voice` | Edge 音色，如 zh-CN-XiaoyiNeural。与 @audio 互斥 |

### 素材与画面

工作台的“导入素材”会在当前工程的 assets 目录保存副本，随后弹出差异确认。外部文件名会重命名，取消更改不会删除素材。也可以手工写相对路径。只接受 assets 目录直接子文件，文件名使用字母、汉字、数字、点、下划线或连字符。支持 PNG、JPEG、WebP、MP4、MOV、WebM、WAV、MP3、FLAC、M4A 和 AAC，实际编码支持取决于 FFmpeg。画面居中裁切，视频过短时循环，过长时截断。音频过长超过一帧会报错，过短时留白。全片配乐循环，旁白出现时降低音量。请只导入可信素材。

title 显示标题和一行副标题。code 逐行显示最多 12 行代码。bars 正文每行写名称和非负数值，最多 6 行。flow 正文每行一个节点，支持 2 至 5 个节点。ride 是示例专用风景动画。内置图形没有对长文本做完整排版，发布前请检查实际画面。

```bash
videomd render examples/code.video.md -o exports/intro.mp4 --height 1080
```

`--height` 表示短边，可选 360、480、720、1080。画面缓存位于工程旁的 `.videomd/clips/`。缓存键包含源文件中的镜头属性、所用画面素材内容、帧率、输出尺寸、字体和渲染器代码。清理缓存不会修改工程。升级系统字体库或 FFmpeg 后如需重建可手动移走缓存。取消任务在帧或阶段边界生效，已完成的镜头可供下次复用。导出同名目标会替换 MP4、SRT 和 render.json，避免将目标设置成输入素材。

### 版本和 AI 补丁

`videomd compile` 会返回 `film`、帧时间线、源行号和版本摘要。仅 `film` 是可移植的 VideoSpec。通过 `videomd schema film` 和 `videomd schema edit` 可获取 JSON Schema。工作台保存和 CLI 应用修改时保留旧文本快照，历史恢复会先给出对比。快照只包含源文件，素材和最终版本请用 Git 管理。工作台同时只编辑启动时指定的一份文件，打开其他文档会载入到草稿。

下面只修改一个镜头。先执行 `cp examples/ride.video.md movie.video.md`（请使用空目录或不存在的目标）。

```bash
python - <<'PY'
import json
from pathlib import Path
from videomd import revision

text = Path("movie.video.md").read_text(encoding="utf-8")
edit = {
    "base": revision(text),
    "changes": [{"id":"bike","field":"duration","value":6}]
}
Path("changes.json").write_text(json.dumps(edit), encoding="utf-8")
PY
videomd patch movie.video.md changes.json
videomd patch movie.video.md changes.json --apply
```

修改后的镜头将规范化输出，未涉及的镜头保留原文。补丁只允许更新已存在的字段，不接受代码或路径操作。若文本已变化，旧补丁会被拒绝。需要增加、重排或删除镜头时，直接修改源文件或调整 JSON 后用 `videomd format` 转回 Markdown。单用户工作台会检查版本，多个独立进程并发写同一文件仍应避免。

### 导出前检查

`videomd check movie.video.md --height 720` 在本地检查导出条件。JSON 报告包含 `valid`、`revision`、`size` 和 `issues`；每条问题有严重级别、镜头 ID（若适用）及源行号（若适用）。导出阻塞项返回非零退出码。只编译文档、不读素材时，继续使用 `videomd compile`。

预检发现字幕超过三行、代码镜头超过十二行、素材缺失或无法初步解码，以及本地配音超过帧对齐后的镜头长度。视频只抽查首帧，不保证长视频后段无坏帧。预检不会联网；`--allow-tts` 仅检查在线配音的本地依赖，时长要等渲染时合成后才能核对。CLI 和工作台渲染都会在绘制镜头前执行预检。

### 模型接入

自然语言修改与智能分镜使用兼容 `/chat/completions` 的服务。显式选择在线功能时会发送工程内容或原文，可能产生费用。密钥从进程环境读取，不要写进工程或提交到 Git。示例以本地兼容接口为例，模型名替换为本机已部署的模型。

```bash
export VIDEOMD_BASE_URL=http://127.0.0.1:11434/v1
export VIDEOMD_MODEL=your-chat-model
# 需要鉴权时在环境里设置 VIDEOMD_API_KEY
videomd draft article.txt --ai > draft.video.md
videomd ai movie.video.md "把 bike 的字幕改为 我骑车去上学" --save-patch changes.json
# 审核 JSON 输出里的 diff 和 impact 后，再应用同一份补丁：
videomd patch movie.video.md changes.json --apply
```

`ai` 返回补丁、文本差异和预计镜头影响，不直接改源文件。3.1 移除了 `ai --apply`，避免第二次模型调用产生未经审核的新内容。已有同名补丁不会被覆盖。工作台也可并排比较修改前后的镜头中间帧。复用预测以导出设置、素材和渲染环境不变为前提；实际结果以渲染报告为准。模型必须返回有效 JSON，否则拒绝修改。若服务支持 `/images/generations` 和 `response_format=b64_json`，设置 `VIDEOMD_IMAGE_MODEL` 后可用 `videomd image movie.video.md bike "雨后的乡道"`。这会请求一张图片并保存到 assets，即使不加 --apply 也会发起计费请求。

`pip install -e '.[speech]'` 安装 Edge TTS。每个需要语音的镜头添加 `@voice zh-CN-XiaoyiNeural` 和一行引用文本，然后执行 `videomd render movie.video.md -o film.mp4 --allow-tts`。渲染含在线语音的镜头会再次请求配音，若要固定音色和音频请使用本地文件。工作台的试播不授权联网，请改用导出并勾选授权项。

### Coding Agent

安装 `pip install -e '.[agent]'` 后将下面配置合并到支持 stdio 的客户端，替换为实际虚拟环境的绝对路径。

```json
{"mcpServers":{"videomd":{"command":"/path/to/.venv/bin/videomd","args":["mcp"]}}}
```

先调用 video_schema 了解字段，再用 video_draft 生成初稿或将已有文本传给 video_compile，读取镜头 ID 和 revision。用 video_patch 返回修改后的 Markdown、diff 与预计镜头影响。MCP 工具只处理调用方提供的文本，不读取任意文件或执行命令。审核后，由客户端保存 Markdown，再使用 CLI 渲染。

### Python 扩展

```python
from pathlib import Path
from videomd import compile_md, to_markdown, Shot, Film
from videomd.render import render

film = Film(title="片头", shots=[
    Shot(id="start", title="从一次请求开始", duration=3, visual="flow",
         body="浏览器\\n网关\\n服务端")
])
source = to_markdown(film)
Path("demo.video.md").write_text(source, encoding="utf-8")
render(compile_md(source), Path("."), Path("demo.mp4"))
```

若要增加内置渲染器，在 spec.py 的 Shot 中增加受校验的类型和约束，在 paint.py 中按归一化时间绘制单帧。预览、导出共用同一绘制函数。也可由外部引擎生成 MP4 后作为视频素材引用。
