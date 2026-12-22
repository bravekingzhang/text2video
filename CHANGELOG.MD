# 3.1.0

- 导出前在本地检查字幕、代码行数、素材和配音长度，返回可定位到镜头和源行的问题。
- AI 修改可保存为带源文档版本的固定补丁，审查后应用不再请求模型；工作台支持前后帧比较，CLI、工作台和 MCP 返回预计镜头影响。
- 旧的 `ai --apply` 改为 `ai --save-patch` 后执行 `patch --apply`。Markdown 文档格式仍为 v3。

# 增加了 pollinations-ai 模型

不用 huggingface 模型也可以生成图片啦
