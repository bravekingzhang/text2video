"""Frame-based video assembly. Cache only silent, closed-GOP clips."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import subprocess as sp
import tempfile
import wave

import numpy as np
from PIL import Image, ImageOps

from . import paint, revision
from .spec import Film

RATE = 48000
FORMATS = {".mp4":"mov", ".mov":"mov", ".webm":"matroska", ".m4a":"mov",
           ".wav":"wav", ".mp3":"mp3", ".aac":"aac", ".aiff":"aiff", ".flac":"flac"}
FF = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-threads", "2", "-filter_threads", "1"]


def run(args, timeout=300):
    result = sp.run(args, capture_output=True, timeout=timeout)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace")[-700:] or "命令执行失败")
    return result.stdout


def media_args(path):
    fmt = FORMATS.get(path.suffix.lower())
    if not fmt:
        raise ValueError(f"不支持该素材类型 {path.name}")
    return ["-protocol_whitelist", "file", "-f", fmt, "-i", str(path.resolve())]


def asset(root, name):
    path = (root / name).resolve()
    if path.parent != root.resolve() / "assets" or not path.is_file() or path.is_symlink():
        raise ValueError(f"请在工程 assets 目录放入 {name}")
    return path


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def dimensions(film, height):
    long = (round(height * 16/9) + 1)//2*2
    return {"16:9": (long,height), "9:16": (height,long), "1:1": (height,height)}[film.aspect]


def export_dimensions(film, height):
    if type(height) is not int or height not in (360, 480, 720, 1080):
        raise ValueError("请使用 360、480、720 或 1080")
    return dimensions(film, height)


def visual_content(shot):
    return shot.model_dump(exclude={"audio", "voice"})


def still(path):
    with Image.open(path, formats=["JPEG","PNG","WEBP"]) as im:
        if im.width * im.height > 40000000:
            raise ValueError("图片超过 4000 万像素")
        return ImageOps.exif_transpose(im).convert("RGB")


def preview(shot, root, size, progress, fps):
    media = None
    if shot.source:
        path = asset(root, shot.source)
        if shot.visual == "image":
            media = still(path)
        else:
            time = max(0, (round(shot.duration*fps)-1)*progress/fps)
            buf = run(FF + ["-stream_loop","-1"] + media_args(path) +
                      ["-ss", str(time), "-frames:v", "1", "-f","image2pipe","-vcodec","png","-"])
            media = Image.open(io.BytesIO(buf)).convert("RGB")
    return paint.frame(shot, size, progress, media)


def encode(shot, root, size, fps, frames, dest, cancelled):
    w, h = size
    source = asset(root, shot.source) if shot.source else None
    media = still(source) if shot.visual=="image" else None
    decode = None
    fmt = ["-pix_fmt","rgb24","-f","rawvideo"]
    args = FF + ["-s",f"{w}x{h}", "-r",str(fps)] + fmt + [
        "-i","-", "-an","-c:v","libx264","-threads","3","-preset","veryfast",
        "-crf","17","-pix_fmt","yuv420p","-bf","0","-video_track_timescale","90000",str(dest)]
    with tempfile.TemporaryFile() as log:
        if shot.visual=="video":
            filters = f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
            decode = sp.Popen(FF + ["-stream_loop","-1"] + media_args(source) +
                              ["-an","-vf",filters,"-frames:v",str(frames)]+fmt+["-"],
                              stdout=sp.PIPE, stderr=log)
        try:
            with sp.Popen(args, stdin=sp.PIPE, stderr=log) as encoder:
                try:
                    for i in range(frames):
                        if cancelled():
                            raise InterruptedError("已取消")
                        if decode:
                            buf = decode.stdout.read(w*h*3)
                            if len(buf) != w*h*3:
                                raise ValueError("无法解码视频 " + shot.source)
                            media = Image.frombytes("RGB", size, buf)
                        image = paint.frame(shot, size, i/(frames-1), media)
                        encoder.stdin.write(image.tobytes())
                    encoder.stdin.close()
                    encoder.wait(timeout=60)
                except BrokenPipeError:
                    pass
                if encoder.returncode:
                    log.seek(0)
                    raise ValueError(log.read().decode(errors="replace")[-800:])
        finally:
            if decode:
                decode.kill()
                decode.stdout.close()
                decode.wait()


def theme(start, count, total):
    """Original arpeggiated score, using absolute sample positions across cuts."""
    out = np.zeros(count)
    step = RATE//2
    notes = (62,69,74,78,81,78,74,69,59,66,71,74,78,74,71,66,
             55,62,67,71,74,78,74,71,57,64,69,73,76,73,69,64)
    for i in range(max(0,start//step-5), (start+count-1)//step+1):
        a, b = max(start, i*step), min(start+count, i*step+5*step)
        if a>=b:
            continue
        t = np.arange(a-i*step,b-i*step)/RATE
        phase = 2*np.pi*440*2**((notes[i%32]-69)/12)*t
        env = np.minimum(1,t*90)*np.exp(-2.6*t)
        out[a-start:b-start] += .12*env*(np.sin(phase)+.24*np.sin(2*phase)+.08*np.sin(3*phase))
        if i%8 == 0:
            out[a-start:b-start] += .09*np.sin(phase/2)*np.minimum(1,t*10)*np.exp(-1.2*t)
    return out*np.clip((total-start-np.arange(count))/(RATE*1.15),0,1)


def audio(path, samples, loop=False, offset=0, *, timeout=300):
    args = FF + (["-stream_loop","-1"] if loop else []) + media_args(path)
    if offset:
        args += ["-ss", str(offset/RATE)]
    raw = run(args+["-vn","-ac","1","-ar",str(RATE),"-t",str(samples/RATE),"-f","f32le","-"], timeout=timeout)
    return np.frombuffer(raw, dtype="<f4")


def speech(shot, temp, allow_tts):
    if not allow_tts:
        raise ValueError("@voice 会发送旁白到 Edge TTS，请显式启用 --allow-tts 或改用 @audio")
    path = temp / (shot.id + ".mp3")
    run(["edge-tts","--voice",shot.voice,"--text="+shot.caption,"--write-media",str(path)],90)
    return path


def stamp(sample):
    ms = round(sample * 1000/RATE)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"


def narration_overflows(length, samples, fps):
    return length > samples + RATE//fps


def mix(film, root, temp, allow_tts, cancelled):
    srt = []
    unit = RATE//film.fps
    total = sum(t["frames"] for t in film.timeline())*unit
    with wave.open(str(temp/"audio.wav"),"wb") as f:
        f.setparams((1,2,RATE,0,"NONE","NONE"))
        for shot, slot in zip(film.shots,film.timeline()):
            if cancelled():
                raise InterruptedError("已取消")
            offset, count = slot["start"]*unit, slot["frames"]*unit
            track = np.zeros(count)
            if film.music=="dawn":
                track = theme(offset,count,total)
            elif film.music!="off":
                data = audio(asset(root,film.music),count,True,offset)
                track[:len(data)] = data*.20
            if shot.voice or shot.audio:
                source = speech(shot,temp,allow_tts) if shot.voice else asset(root,shot.audio)
                voice = audio(source,count+RATE//10)
                if narration_overflows(len(voice), count, film.fps):
                    raise ValueError(f"{shot.id} 的配音超过镜头长度，请增加 @duration")
                track[:len(voice)] *= .38
                track[:len(voice)] += voice[:count]
            f.writeframes((np.clip(track,-1,1)*32767).astype("<i2").tobytes())
            if shot.caption:
                srt.append(f"{len(srt)+1}\n{stamp(offset)} --> {stamp(offset+count)}\n{shot.caption}\n")
    return "\n".join(srt)



def probe(path):
    return json.loads(run(["ffprobe","-v","error","-show_entries",
                          "stream=codec_name,codec_type,width,height,nb_frames,duration",
                          "-of","json",str(path.resolve())]))["streams"]


def render(film: Film, root: Path, output: Path, *, height=720, allow_tts=False,
           progress=lambda *args: None, cancelled=lambda: False, cache=None, locations=None):
    from .preflight import inspect_film, require_clean

    size = export_dimensions(film, height)
    if output.suffix.lower() != ".mp4":
        raise ValueError("请指定 .mp4 文件")
    progress(0, len(film.shots)+1, "导出预检")
    require_clean(inspect_film(film, root, height=height, allow_tts=allow_tts,
                               locations=locations, cancelled=cancelled))
    cache = (cache or root / ".videomd" / "clips").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    font = Path(paint.font_path())
    salt = [file_hash(Path(__file__)),file_hash(Path(paint.__file__)),
            file_hash(font) if font.exists() else str(font),size,film.fps]
    clips = []
    hits = []
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        temp = Path(folder)
        for i,(shot,slot) in enumerate(zip(film.shots,film.timeline())):
            if cancelled():
                raise InterruptedError("已取消")
            visual = visual_content(shot)
            if shot.source:
                visual["source"] = file_hash(asset(root,shot.source))
            key = revision(json.dumps([visual,salt],sort_keys=True))
            clip = cache / (key+".mp4")
            hit = clip.is_file() and clip.stat().st_size > 0
            if hit:
                hits.append(shot.id)
            else:
                progress(i,len(film.shots)+1,"绘制 " + shot.title)
                with tempfile.TemporaryDirectory(dir=cache) as work:
                    part = Path(work)/"part.mp4"
                    encode(shot, root, size, film.fps, slot["frames"], part, cancelled)
                    part.replace(clip)
            clips.append(key)
            progress(i+1,len(film.shots)+1,("复用 " if hit else "完成 ") + shot.title)
        progress(len(clips),len(clips)+1,"混音并校验")
        srt = mix(film,root,temp,allow_tts,cancelled)
        with tempfile.TemporaryDirectory(dir=cache) as subdir:
            listing = Path(subdir)/"clips.txt"
            listing.write_text("".join(f"file '../{key}.mp4'\nduration {slot['frames']/film.fps:.9f}\n"
                                       for key,slot in zip(clips,film.timeline())))
            movie = temp/"movie.mp4"
            run(FF+["-f","concat","-safe","0","-i",str(listing),"-i",str(temp/"audio.wav"),
                    "-c:v","copy","-c:a","aac","-b:a","160k","-movflags","+faststart",str(movie)])
        streams = probe(movie)
        frames = sum(x["frames"] for x in film.timeline())
        if (len(streams)!=2 or int(streams[0].get("nb_frames",0))!=frames or
                any(abs(float(x["duration"])-frames/film.fps)>1/film.fps for x in streams)):
            raise ValueError("导出校验失败，音画时长或视频帧数不匹配")
        if cancelled():
            raise InterruptedError("已取消")
        report = dict(frames=frames, fps=film.fps, size=size, reused=hits,
                      clips=dict(zip((s.id for s in film.shots),clips)), streams=streams)
        (temp/"sub.srt").write_text(srt,encoding="utf-8")
        (temp/"out.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        for name,ext in [("sub.srt",".srt"),("out.json",".render.json"),("movie.mp4",".mp4")]:
            (temp/name).replace(output.with_suffix(ext))
        progress(len(clips)+1,len(clips)+1,"完成")
        return report
