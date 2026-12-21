# 把视频写进 Git
@fps 24
@music dawn

## 一次只改一个镜头 {#intro}
@duration 3s

Video Markdown  /  03

> 改一句字幕，要重新渲染整部片子吗？

## 镜头有自己的名字 {#source}
@duration 5s
@visual code

```markdown
## 晨光 {#morning}
@duration 3s
@visual ride
@motion sky

> 天刚亮，我就出门了。
```

> 给镜头取个固定的名字，比如 morning。

## 从源文件到成片 {#pipeline}
@duration 4s
@visual flow
@color #ffb375

Markdown
VideoSpec
缓存检查
MP4

> 先把文本编译成镜头，再检查哪些画面能复用。

## 四个镜头，改动一个 {#cache}
@duration 4s
@visual bars

复用 3
重绘 1

> 另外三个镜头可以直接从缓存读取。
