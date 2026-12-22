"""Single-project studio. One local process owns the render queue."""
import io
import json
import mimetypes
import os
import re
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import author, draft, revision
from .render import dimensions, preview, render
from .spec import compile_md, describe, parse
from .preflight import preflight

STATIC = Path(__file__).parent/"static"
SUFFIXES = {".mp3",".mp4",".webm",".mov",".jpg",".jpeg",".png",".webp",".wav",".flac",".aac",".m4a"}


class Project:
    def __init__(self,path):
        if not path.name.endswith(".md"):
            raise ValueError("请选择 Markdown 文件")
        self.path = path.absolute()
        self.root = self.path.parent
        self.root.mkdir(parents=True,exist_ok=True)
        self.history = self.root/".videomd"/"history"/path.name
        if not path.exists():
            with path.open("x",encoding="utf-8") as f:
                f.write((STATIC/"ride.video.md").read_text(encoding="utf-8"))
        self.lock = threading.Lock()
        self.status = {}
        self.cancel = threading.Event()
        self.token = secrets.token_urlsafe(32)
        self.exports = self.root/"exports"

    def start(self,text,height,tts):
        locations = {}
        film, _ = parse(text, locations=locations)
        if type(height) is not int or height not in (360,480,720,1080):
            raise ValueError("无效分辨率")
        with self.lock:
            if self.status.get("running"):
                raise ValueError("已有任务正在导出")
            uid = secrets.token_hex(10)
            self.status = dict(id=uid,running=True,progress=0,message="准备中",revision=revision(text))
            self.cancel.clear()

        def progress(done,total,message):
            self.status.update(progress=done/total,message=message)

        def worker():
            try:
                report = render(film,self.root,self.exports/(uid+".mp4"),height=height,
                                allow_tts=tts,progress=progress,cancelled=self.cancel.is_set,
                                locations=locations)
                self.status.update(report=report)
            except Exception as e:
                self.status.update(error=str(e))
            finally:
                self.status.update(running=False)

        threading.Thread(target=worker,daemon=True).start()
        return self.status.copy()

    def api(self,route,req):
        text = req.get("text","")
        if route=="load":
            source = self.path.read_text(encoding="utf-8")
            return dict(name=self.path.name,text=source,base=revision(source),
                        ai=bool(os.getenv("VIDEOMD_MODEL")),image=bool(os.getenv("VIDEOMD_IMAGE_MODEL")))
        if route=="compile":
            return describe(text)
        if route=="check":
            return preflight(text,self.root,height=req["height"],allow_tts=req.get("tts") is True)
        if route=="save":
            with self.lock:
                return dict(base=author.save(self.path,text,req["base"]))
        if route=="history":
            return [dict(base=p.stem,date=int(p.stat().st_mtime)) for p in
                    sorted(self.history.glob("*.md"),key=lambda p:-p.stat().st_mtime)[:80]]
        if route=="restore" and re.fullmatch("[a-f0-9]{64}",req["base"]):
            old = (self.history/(req["base"]+".md")).read_text(encoding="utf-8")
            return dict(text=old,diff=author.diff(text,old))
        if route=="patch":
            return author.review_edit(text,req["edit"])
        if route=="draft":
            return dict(text=author.storyboard(text) if req.get("ai") else draft(text))
        if route=="ai":
            return author.propose(text,req["instruction"])
        if route=="image":
            new = author.illustrate(text,self.root,req["id"],req["instruction"])
            return dict(text=new,diff=author.diff(text,new))
        if route=="preview":
            film = compile_md(text)
            n = req["index"]
            im = preview(film.shots[n],self.root,dimensions(film,360 if req.get("small") else 480),
                         max(0,min(1,float(req["p"]))),film.fps)
            buffer = io.BytesIO()
            im.save(buffer,format="JPEG",quality=90)
            return buffer.getvalue()
        if route=="render":
            return self.start(text,req["height"],req.get("tts") is True)
        if route=="status":
            return self.status.copy()
        if route=="cancel" and req["id"]==self.status.get("id"):
            self.cancel.set()
            return {}
        raise ValueError("未知操作")

    def upload(self,name,stream,length):
        ext = Path(name).suffix.lower()
        if ext not in SUFFIXES:
            raise ValueError("仅支持本地图片、音频和视频")
        folder = self.root/"assets"
        if folder.is_symlink():
            raise ValueError("assets 不能为符号链接")
        folder.mkdir(exist_ok=True)
        path = folder/(secrets.token_hex(10)+ext)
        with path.open("xb") as f:
            while length:
                chunk = stream.read(min(65536,length))
                if not chunk:
                    raise ValueError("文件传输中断")
                f.write(chunk)
                length -= len(chunk)
        return dict(path="assets/"+path.name)


class Handler(BaseHTTPRequestHandler):
    def valid_host(self):
        return self.headers.get("Host") in {f"{h}:{self.server.server_port}" for h in ("127.0.0.1","localhost")}

    def send(self,raw,kind="application/json",status=200):
        if kind=="application/json":
            raw=json.dumps(raw,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        project=self.server.project
        if self.path=="/":
            html=(STATIC/"index.html").read_text(encoding="utf-8").replace("TOKEN_VALUE",project.token)
            return self.send(html.encode(),"text/html; charset=utf-8")
        if self.path in {"/studio.js","/style.css","/ride.video.md","/code.video.md"}:
            path=STATIC/self.path[1:]
            return self.send(path.read_bytes(),mimetypes.guess_type(path.name)[0] or "text/plain")
        if re.fullmatch(r"/exports/[a-f0-9]{20}\.(mp4|srt|render\.json)",self.path):
            path=project.exports/self.path.split("/")[-1]
            if path.is_file() and not path.is_symlink():
                size=path.stat().st_size
                rg=re.fullmatch(r"bytes=(\d+)-(\d*)",self.headers.get("Range",""))
                start,end=(int(rg[1]), min(size-1,int(rg[2] or size-1))) if rg else (0,size-1)
                if rg and start>end:
                    return self.send_error(416)
                self.send_response(206 if rg else 200)
                self.send_header("Content-Type","video/mp4" if path.suffix==".mp4" else "application/octet-stream")
                self.send_header("Accept-Ranges","bytes")
                if rg:
                    self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length",str(end-start+1))
                self.end_headers()
                with path.open("rb") as f:
                    f.seek(start)
                    left=end-start+1
                    while left>0:
                        chunk=f.read(min(left,65536))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left-=len(chunk)
                return
        self.send_error(404)

    def do_POST(self):
        project=self.server.project
        if not self.valid_host() or self.headers.get("X-VideoMD")!=project.token:
            return self.send_error(403)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=256*1024*1024:
                raise ValueError("单个文件上限 256 MB")
            if self.path=="/upload":
                return self.send(project.upload(urllib.parse.unquote(self.headers["X-Name"]),self.rfile,n))
            if n>1024*1024:
                raise ValueError("工程过大")
            data=project.api(self.path[1:],json.loads(self.rfile.read(n)))
            if isinstance(data,bytes):
                return self.send(data,"image/jpeg")
            self.send(data)
        except (ConnectionError,BrokenPipeError):
            return
        except Exception as e:
            self.send(dict(error=str(e)),status=400)


def serve(path,port=5001,desktop=False):
    host = "0.0.0.0" if os.getenv("VIDEOMD_CONTAINER")=="1" else "127.0.0.1"
    server=ThreadingHTTPServer((host,port), Handler)
    server.project=Project(path)
    print(f"Video Markdown Studio · http://127.0.0.1:{server.server_port}",flush=True)
    if not desktop:
        return server.serve_forever()
    try:
        import webview
    except ImportError:
        raise ValueError("请安装桌面依赖 pip install '.[desktop]'") from None
    threading.Thread(target=server.serve_forever,daemon=True).start()
    webview.create_window("VideoMD · "+path.name, f"http://127.0.0.1:{server.server_port}",
                          width=1360,height=850,min_size=(760,600))
    try:
        webview.start()
    finally:
        server.shutdown()
        server.server_close()
