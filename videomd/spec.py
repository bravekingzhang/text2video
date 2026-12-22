"""The document is authoritative. All source locations are 1-based lines."""
import hashlib
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

IDENT = r"[a-zA-Z][a-zA-Z0-9_-]{0,47}"
HEADING = re.compile(r"## (.+?) +\{#(" + IDENT + r")\} *$")
PATH = r"^assets/[\w.-]+$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Shot(Strict):
    id: str = Field(pattern="^" + IDENT + "$")
    title: str = Field(min_length=1, max_length=120)
    duration: float = Field(ge=0.5, le=120, allow_inf_nan=False)
    visual: Literal["title", "code", "bars", "flow", "ride", "image", "video"] = "title"
    caption: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=2000)
    source: str | None = Field(default=None, pattern=PATH)
    audio: str | None = Field(default=None, pattern=PATH)
    voice: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,60}$")
    color: str = Field(default="#7cead2", pattern="^#[0-9a-fA-F]{6}$")
    # Optional camera direction for a still or the procedural landscape.
    motion: Literal["wide", "close", "sky", "rainbow", "still"] = "wide"

    @model_validator(mode="after")
    def coherent(self):
        if bool(self.source) != (self.visual in ("image", "video")):
            raise ValueError("image / video 需要 @source，其他镜头不能设置 @source")
        if self.audio and self.voice:
            raise ValueError("@audio 和 @voice 只能选一个")
        if self.voice and not self.caption:
            raise ValueError("配音需要 > 旁白")
        if self.visual == "bars":
            if not 1 <= len(self.body.splitlines()) <= 6:
                raise ValueError("bars 需要 1 到 6 行数据")
            for row in self.body.splitlines():
                if not re.fullmatch(r".{1,30} +\d{1,8}(?:\.\d{1,4})?", row):
                    raise ValueError("数据格式示例：首屏 300")
        if self.visual == "flow" and not 2 <= len(self.body.splitlines()) <= 5:
            raise ValueError("flow 需要 2 到 5 行节点")
        if self.visual == "code" and not self.body:
            raise ValueError("code 需要代码块")
        return self


class Film(Strict):
    version: Literal[3] = 3
    title: str = Field(min_length=1, max_length=120)
    aspect: Literal["16:9", "9:16", "1:1"] = "16:9"
    fps: Literal[24, 25, 30] = 24
    music: str = Field(default="off", pattern=r"^(off|dawn|assets/[\w.-]+)$")
    shots: list[Shot] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def unique(self):
        ids = [s.id for s in self.shots]
        if len(ids) != len(set(ids)):
            raise ValueError("镜头 ID 重复")
        if sum(s.duration for s in self.shots) > 3600:
            raise ValueError("单个工程上限 60 分钟")
        return self

    def timeline(self):
        pos = 0
        items = []
        for s in self.shots:
            frames = round(s.duration * self.fps)
            items.append(dict(id=s.id, start=pos, frames=frames))
            pos += frames
        return items


def revision(text):
    return hashlib.sha256(text.encode()).hexdigest()


def parse(text, *, locations=None):
    if len(text.encode()) > 512000:
        raise ValueError("文档超过 500 KB")
    opts, shots, starts = {}, [], []
    current, body, captions = None, [], []
    fenced = False

    def finish():
        if current is None:
            return
        current.update(body="\n".join(body).strip("\n"), caption=" ".join(captions))
        try:
            shots.append(Shot.model_validate(current))
        except ValidationError as e:
            raise ValueError(f"第 {starts[-1]} 行 {current['id']}：{e}") from e

    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        error = f"第 {i} 行："
        if line.startswith('```'):
            if current is None:
                raise ValueError(error + "代码块应放在镜头内")
            if not fenced and locations is not None:
                locations.setdefault(current["id"], {}).setdefault("body", i)
            fenced = not fenced
        elif fenced:
            body.append(raw)
        elif not line:
            continue
        elif line.startswith("# ") and current is None and "title" not in opts:
            opts["title"] = line[2:].strip()
        elif line.startswith("## "):
            match = HEADING.fullmatch(line)
            if not match:
                raise ValueError(error + "请使用 ## 镜头名 {#id}")
            finish()
            starts.append(i)
            current = dict(id=match[2], title=match[1])
            if locations is not None:
                locations[current["id"]] = {"shot": i}
            body, captions = [], []
        elif line.startswith("@"):
            key, _, value = line[1:].partition(" ")
            target = current if current is not None else opts
            allowed = ({"aspect", "fps", "music"} if current is None else
                       set(Shot.model_fields) - {"id", "title", "body", "caption"})
            if key not in allowed or key in target or not value.strip():
                raise ValueError(error + "未知、重复或空指令 @" + key)
            value = value.strip()
            try:
                if key == "duration":
                    value = float(value.removesuffix("s"))
                if key == "fps":
                    value = int(value)
            except ValueError:
                raise ValueError(error + "数字格式错误") from None
            target[key] = value
            if locations is not None:
                locations.setdefault(current["id"] if current else "", {})[key] = i
        elif current is None or line.startswith("# "):
            raise ValueError(error + "需要 # 片名 或 ## 镜头名 {#id}")
        elif line.startswith(">"):
            captions.append(line[1:].strip())
            if locations is not None:
                locations[current["id"]].setdefault("caption", i)
        else:
            body.append(raw.rstrip())
    if fenced:
        raise ValueError("代码块没有闭合")
    finish()
    return Film(**opts, shots=shots), starts


def compile_md(text: str) -> Film:
    return parse(text)[0]


class Change(Strict):
    id: str = Field(pattern="^" + IDENT + "$")
    field: Literal["title", "duration", "visual", "source", "audio", "voice",
                   "color", "motion", "body", "caption"]
    value: str | float | None


class Edit(Strict):
    base: str = Field(pattern=r"^[a-f0-9]{64}$")
    changes: list[Change] = Field(min_length=1, max_length=100)


def shot_md(s):
    lines = [f"## {s.title} {{#{s.id}}}", f"@duration {str(s.duration).removesuffix('.0')}s"]
    for key, value in s.model_dump(exclude_defaults=True).items():
        if key not in ("id", "title", "duration", "caption", "body"):
            lines.append(f"@{key} {value}")
    if s.body:
        lines.extend(["", "```", s.body, "```"])
    if s.caption:
        lines.extend(["", "> " + s.caption])
    return "\n".join(lines) + "\n"


def to_markdown(film: Film) -> str:
    """Canonical source for generated films. Refuse lossy output."""
    film = Film.model_validate(film.model_dump())
    doc = f"# {film.title}\n@aspect {film.aspect}\n@fps {film.fps}\n@music {film.music}\n\n"
    doc += "\n".join(shot_md(s) for s in film.shots)
    if compile_md(doc) != film:
        raise ValueError("不能无损转换为 Markdown，请检查换行和代码块")
    return doc


def patch(text: str, edit: dict) -> str:
    """Compare-and-swap, validate atomically and preserve untouched source blocks."""
    change = Edit.model_validate(edit)
    if change.base != revision(text):
        raise ValueError("版本冲突，请重新读取工程")
    film, starts = parse(text)
    lines = text.splitlines(keepends=True)
    targets = {s.id: s.model_dump() for s in film.shots}
    changed = set()
    for item in change.changes:
        if item.id not in targets:
            raise ValueError("镜头不存在：" + item.id)
        targets[item.id][item.field] = item.value
        changed.add(item.id)
    expected = Film(**{**film.model_dump(), "shots": list(targets.values())})
    for n in reversed(range(len(starts))):
        shot = expected.shots[n]
        if shot.id in changed:
            end = starts[n+1]-1 if n+1 < len(starts) else len(lines)
            lines[starts[n]-1:end] = [shot_md(shot) + "\n"]
    result = "".join(lines)
    if compile_md(result) != expected:
        raise ValueError("修改不能无损表示为 Markdown")
    return result


def draft(text: str) -> str:
    """Offline rough cut: keep paragraphs together and split long clauses."""
    if not text.strip() or len(text) > 12000:
        raise ValueError("请输入 1 到 12000 个字符")
    parts = []
    for paragraph in text.strip().splitlines():
        chunk = ""
        for clause in re.split(r"(?<=[。！？.!?，,])", paragraph.strip()):
            if len(chunk + clause) > 42 and chunk:
                parts.append(chunk)
                chunk = ""
            chunk += clause
            while len(chunk) > 42:
                parts.append(chunk[:42])
                chunk = chunk[42:]
        if chunk:
            parts.append(chunk)
    out = ["# 新建短片\n"]
    for i, p in enumerate(parts, 1):
        out.append(shot_md(Shot(id=f"s{i:03}", title=p[:18], caption=p,
                                duration=max(3, round(len(p)/4.5, 1)))))
    doc = "\n".join(out)
    compile_md(doc)
    return doc


def describe(text):
    film, starts = parse(text)
    return dict(revision=revision(text), film=film.model_dump(),
                timeline=film.timeline(), lines=starts)
