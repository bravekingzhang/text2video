"""Offline export diagnostics. No cache writes or synthesis."""
from pathlib import Path
import shutil
import subprocess

from PIL import Image

from . import paint
from . import render as media
from .spec import parse, revision


def inspect_film(film, root, *, height=720, allow_tts=False, locations=None,
                 cancelled=lambda: False):
    size = media.export_dimensions(film, height)
    issues = []
    locations = locations or {}
    checked = {}

    def issue(code, message, field, shot=None, severity="error"):
        where = locations.get(shot or "", {})
        issues.append(dict(code=code, severity=severity, message=message, shot=shot,
                           field=field, line=where.get(field, where.get("shot"))))

    def inspect_asset(name, kind, field, shot=None, samples=None):
        key = (name, kind, samples)
        if key not in checked:
            try:
                path = media.asset(root, name)
            except (ValueError, OSError, RuntimeError):
                checked[key] = ("asset_unavailable", f"素材不存在或不在工程 assets 目录：{name}")
            else:
                result = None
                try:
                    if kind == "image":
                        with media.still(path):
                            pass
                    elif kind == "video":
                        raw = media.run(media.FF + media.media_args(path) + [
                            "-map", "0:v:0", "-an", "-frames:v", "1", "-f", "framecrc", "-"],
                            timeout=15)
                        if not any(row and not row.startswith(b"#") for row in raw.splitlines()):
                            raise ValueError("缺少可解码视频帧")
                    else:
                        length = len(media.audio(path, samples + media.RATE//10 if samples else
                                                 media.RATE//10, timeout=15))
                        if not length:
                            raise ValueError("缺少可解码音频")
                        if samples and media.narration_overflows(length, samples, film.fps):
                            result = ("narration_too_long", f"配音 {name} 超过镜头时长，请增加 @duration 或缩短音频")
                except (ValueError, OSError, subprocess.SubprocessError, Image.DecompressionBombError) as e:
                    result = ("asset_invalid", f"无法读取素材 {name}：{e}")
                checked[key] = result
        if checked[key]:
            issue(*checked[key], field, shot)

    if cancelled():
        raise InterruptedError("已取消")
    for command in ("ffmpeg", "ffprobe"):
        if not shutil.which(command):
            issue("missing_dependency", f"未安装或未找到 {command}", "environment")
    has_tts = allow_tts and bool(shutil.which("edge-tts"))
    if film.music not in ("off", "dawn"):
        inspect_asset(film.music, "audio", "music")
    for shot, slot in zip(film.shots, film.timeline()):
        if cancelled():
            raise InterruptedError("已取消")
        if len(paint.caption_layout(shot.caption, size)) > paint.MAX_CAPTION_LINES:
            issue("caption_overflow", "字幕超过三行，请缩短字幕或拆分镜头", "caption", shot.id)
        if shot.visual == "code" and len(shot.body.splitlines()) > paint.MAX_CODE_LINES:
            issue("code_overflow", "每个代码镜头最多显示 12 行", "body", shot.id)
        if shot.source:
            inspect_asset(shot.source, shot.visual, "source", shot.id)
        if shot.audio:
            inspect_asset(shot.audio, "audio", "audio", shot.id,
                          slot["frames"] * (media.RATE//film.fps))
        if shot.voice:
            if not allow_tts:
                issue("tts_consent_required", "@voice 需要明确授权在线配音，或改用本地 @audio",
                      "voice", shot.id)
            elif not has_tts:
                issue("missing_dependency", "未安装或未找到 edge-tts", "voice", shot.id)
            else:
                issue("tts_duration_unknown", "预检不会联网；生成配音后才会验证音频是否超时",
                      "voice", shot.id, severity="warning")
    return issues


def preflight(text, root: Path, *, height=720, allow_tts=False):
    locations = {}
    film, _ = parse(text, locations=locations)
    issues = inspect_film(film, root, height=height, allow_tts=allow_tts, locations=locations)
    return dict(valid=not any(i["severity"] == "error" for i in issues), revision=revision(text),
                shots=len(film.shots), size=list(media.export_dimensions(film, height)), issues=issues)


def require_clean(issues):
    errors = [i for i in issues if i["severity"] == "error"]
    if errors:
        detail = []
        for e in errors:
            site = (f"第 {e['line']} 行 " if e["line"] else "") + (f"[{e['shot']}] " if e["shot"] else "")
            detail.append(site + e["message"])
        raise ValueError("导出预检未通过：\n" + "\n".join(detail))
