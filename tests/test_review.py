import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.request import Request, urlopen
import wave

from PIL import Image

from videomd import author, compile_md, revision
from videomd.__main__ import cli
from videomd.preflight import preflight
from videomd.render import render
from videomd.studio import Handler, Project


DOC = """# 教程：在 Git 里修改视频
@aspect 9:16

## 打开工作台 {#setup}
@duration 1s

> 打开工作台，载入工程。

## 审阅修改 {#review}
@duration 1s

> 先预览，再保存。
"""


class LocalProject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = self.root/"assets"
        self.assets.mkdir()
        self.file = self.root/"tutorial.video.md"
        self.file.write_text(DOC, encoding="utf-8")
        self.changes = self.root/"review.json"

    def replace(self, text):
        self.file.write_text(text,encoding="utf-8")

    def command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys,"argv",["videomd", *map(str,args)]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                cli()
            except SystemExit as e:
                return (e.code if isinstance(e.code,int) else 1), out.getvalue(), err.getvalue()+str(e)
        return 0,out.getvalue(),err.getvalue()

    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1",0),handler)
        thread = threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join,5)
        self.addCleanup(server.shutdown)
        return server, f"http://127.0.0.1:{server.server_port}"


class PreflightTests(LocalProject):
    def test_short_and_three_line_boundary_for_each_aspect(self):
        for aspect, capacity in [("9:16",60),("1:1",60),("16:9",108)]:
            for height in [360,480,720,1080]:
                with self.subTest(aspect=aspect,height=height):
                    source = DOC.replace("9:16",aspect).replace("先预览，再保存。", "字"*capacity)
                    self.assertTrue(preflight(source,self.root,height=height)["valid"])
                    issue, = preflight(source.replace("字"*capacity,"字"*(capacity+1)),
                                       self.root,height=height)["issues"]
                    self.assertEqual((issue["code"],issue["shot"],issue["line"]),
                                     ("caption_overflow","review",12))

    def test_multiple_diagnostics_and_source_lines(self):
        source = DOC.replace("@aspect 9:16","@aspect 9:16\n@music assets/missing.wav")
        source = source.replace("@duration 1s\n\n> 先", "@duration 1s\n@visual code\n\n```\n" +
                                "\n".join(["@source in fence"]*13)+"\n```\n\n> 先")
        source = source.replace("@duration 1s\n\n> 打开", "@duration 1s\n@visual image\n@source assets/missing.png\n\n> 打开")
        code = preflight(source,self.root)["issues"]
        self.assertEqual([(i["code"], i["shot"], i["line"]) for i in code],
                         [("asset_unavailable",None,3),("asset_unavailable","setup",8),("code_overflow","review",16)])

    def test_cli_preflight_and_render_reject_before_creating_outputs(self):
        self.replace(DOC.replace("先预览，再保存。","字"*61))
        code,out,_ = self.command("check",self.file,"--height",360)
        self.assertEqual(code,1)
        self.assertFalse(json.loads(out)["valid"])
        self.assertEqual(json.loads(out)["issues"][0]["line"],12)
        export = self.root/"exports"/"out.mp4"
        code,_,err = self.command("render",self.file,"--height",360,"-o",export)
        self.assertEqual(code,1)
        self.assertIn("第 12 行 [review]",err)
        self.assertFalse(export.parent.exists())
        self.assertFalse((self.root/".videomd").exists())
        self.assertEqual(self.command("compile",self.file)[0],0)

    def test_missing_dependency_and_tts_opt_in_never_synthesizes(self):
        voiced = DOC.replace("@duration 1s\n\n> 先","@duration 1s\n@voice zh-CN-XiaoyiNeural\n\n> 先")
        with patch("videomd.preflight.shutil.which",side_effect=lambda name: "/bin/"+name if name!="edge-tts" else None), \
                patch("videomd.render.speech",side_effect=AssertionError("network not allowed")):
            self.assertEqual(preflight(voiced,self.root)["issues"][0]["code"],"tts_consent_required")
            self.assertEqual(preflight(voiced,self.root,allow_tts=True)["issues"][0]["code"],"missing_dependency")
        with patch("videomd.preflight.shutil.which",return_value="/bin/fake"), \
                patch("videomd.render.speech",side_effect=AssertionError("network not allowed")):
            report = preflight(voiced,self.root,allow_tts=True)
            self.assertTrue(report["valid"])
            self.assertEqual(report["issues"][0]["severity"],"warning")
        with patch("videomd.preflight.shutil.which",return_value=None):
            self.assertEqual(len(preflight(DOC,self.root)["issues"]),2)

    def test_local_narration_checks_actual_decoded_samples(self):
        source = DOC.replace("@duration 1s\n\n> 先","@duration 1s\n@audio assets/voice.wav\n\n> 先")
        path = self.assets/"voice.wav"
        for samples, valid in [(50000,True),(50001,False),(60000,False)]:
            with self.subTest(samples=samples):
                with wave.open(str(path),"wb") as wav:
                    wav.setparams((1,2,48000,0,"NONE","NONE"))
                    wav.writeframes(b"\0\0"*samples)
                report=preflight(source,self.root)
                self.assertEqual(report["valid"],valid)
                if not valid:
                    self.assertEqual(report["issues"][0]["code"],"narration_too_long")
        path.write_bytes(b"not a media file")
        self.assertEqual(preflight(source,self.root)["issues"][0]["code"],"asset_invalid")

    def test_invalid_existing_visuals_and_missing_video_track(self):
        for kind,name in [("image","bad.png"),("video","bad.mp4"),("video","voice.wav")]:
            with self.subTest(kind=kind,name=name):
                path=self.assets/name
                if name.endswith(".wav"):
                    with wave.open(str(path),"wb") as wav:
                        wav.setparams((1,2,48000,0,"NONE","NONE"))
                        wav.writeframes(b"\0\0"*9600)
                else:
                    path.write_bytes(b"not a media file")
                source=DOC.replace("@duration 1s\n\n> 先",f"@duration 1s\n@visual {kind}\n@source assets/{name}\n\n> 先")
                self.assertEqual(preflight(source,self.root)["issues"][0]["code"],"asset_invalid")

    def test_duplicate_media_resolves_once_and_each_shot_gets_its_line(self):
        source=DOC.replace("@duration 1s","@duration 1s\n@visual image\n@source assets/invalid.png")
        path=self.assets/"invalid.png"
        path.touch()
        with patch("videomd.render.still",side_effect=OSError("invalid")) as still:
            issues=preflight(source,self.root)["issues"]
        still.assert_called_once_with(path)
        self.assertEqual([(i["shot"], i["line"]) for i in issues],[("setup",7),("review",14)])

    def test_audio_probe_timeout_and_bad_height(self):
        source = DOC.replace("@aspect 9:16","@aspect 9:16\n@music assets/bed.mp3")
        (self.assets/"bed.mp3").touch()
        with patch("videomd.render.audio",side_effect=subprocess.TimeoutExpired(["ffmpeg"],15)):
            issue,=preflight(source,self.root)["issues"]
        self.assertEqual((issue["code"],issue["field"],issue["line"]),("asset_invalid","music",3))
        with self.assertRaises(ValueError):
            preflight(DOC,self.root,height=360.0)

    def test_missing_assets_through_http_and_studio_render_queue(self):
        server, base = self.serve(Handler)
        server.project = Project(self.file)
        def api(route,data):
            req=Request(base+"/"+route,data=json.dumps(data).encode(),
                        headers={"X-VideoMD":server.project.token})
            with urlopen(req,timeout=5) as response:
                return json.load(response)
        source=DOC.replace("@duration 1s\n\n> 先","@duration 1s\n@audio assets/new.wav\n\n> 先")
        report=api("check",dict(text=source,height=360))
        self.assertEqual(report["issues"][0]["line"],11)
        state=api("render",dict(text=source,height=360))
        deadline=time.monotonic()+5
        while state["running"] and time.monotonic()<deadline:
            time.sleep(.02)
            state=api("status",{})
        self.assertEqual(state["revision"],revision(source))
        self.assertIn("第 11 行 [review]",state["error"])
        self.assertFalse(server.project.exports.exists())


class ReviewTests(LocalProject):
    def proposal(self, field="caption", value="先打开补丁，再看差异。"):
        return dict(base=revision(DOC),changes=[dict(id="review",field=field,value=value)])

    def test_cli_review_does_not_regenerate_or_overwrite_and_rejects_stale(self):
        calls=[]
        class Model(BaseHTTPRequestHandler):
            def do_POST(handler):
                calls.append(handler.path)
                handler.rfile.read(int(handler.headers["Content-Length"]))
                body=json.dumps({"choices":[{"message":{"content":json.dumps(self.proposal())}}]}).encode()
                handler.send_response(200)
                handler.end_headers()
                handler.wfile.write(body)
        _, base = self.serve(Model)
        with patch.dict(os.environ,VIDEOMD_MODEL="stub",VIDEOMD_BASE_URL=base):
            rc,out,_=self.command("ai",self.file,"改字幕","--save-patch",self.changes)
            self.assertEqual(rc,0)
            result=json.loads(out)
            self.assertEqual(result["impact"],dict(rerender=["review"],reusable=["setup"],audio_changed=[]))
            self.assertEqual(json.loads(self.changes.read_text()),result["edit"])
            self.assertEqual(self.file.read_text(),DOC)
            self.assertNotEqual(self.command("ai",self.file,"改字幕","--save-patch",self.changes)[0],0)
            self.assertNotEqual(self.command("ai",self.file,"改字幕","--apply")[0],0)
        self.assertEqual(calls,["/chat/completions"])
        rc,out,_=self.command("patch",self.file,self.changes)
        self.assertEqual((rc,out),(0,result["diff"]))
        self.assertEqual(self.file.read_text(),DOC)
        before=render(compile_md(DOC),self.root,self.root/"before.mp4",height=360)
        rc,out,_=self.command("patch",self.file,self.changes,"--apply")
        self.assertEqual((rc,out),(0,result["diff"]))
        after=render(compile_md(self.file.read_text()),self.root,self.root/"after.mp4",height=360)
        self.assertEqual(after["reused"],["setup"])
        self.assertEqual(before["frames"],after["frames"])
        self.assertNotEqual(before["clips"]["review"],after["clips"]["review"])
        self.assertIn("先打开补丁，再看差异。",(self.root/"after.srt").read_text())
        self.assertNotEqual(self.command("patch",self.file,self.changes,"--apply")[0],0)
        self.assertIn("先打开补丁，再看差异。",self.file.read_text())

    def test_failed_ai_request_does_not_leave_patch_file(self):
        with patch.object(author,"chat",side_effect=ValueError("模型错误")):
            self.assertNotEqual(self.command("ai",self.file,"改字幕","--save-patch",self.changes)[0],0)
        self.assertFalse(self.changes.exists())
        self.assertEqual(self.file.read_text(),DOC)

    def test_audio_only_patch_can_reuse_silent_clips(self):
        info = author.review_edit(DOC,self.proposal("audio","assets/voice.wav"))
        self.assertEqual(info["impact"],dict(rerender=[],reusable=["setup","review"],audio_changed=["review"]))

    def test_studio_returns_impact_and_preview_does_not_save(self):
        studio=Project(self.file)
        result=studio.api("patch",dict(text=DOC,edit=self.proposal()))
        self.assertEqual(result["impact"]["rerender"],["review"])
        before=studio.api("preview",dict(text=DOC,index=1,p=.5,small=True))
        after=studio.api("preview",dict(text=result["text"],index=1,p=.5,small=True))
        self.assertNotEqual(before,after)
        self.assertEqual(self.file.read_text(),DOC)

    def test_can_transfer_source_assets_and_patch_without_cache(self):
        asset=self.assets/"cover.png"
        Image.new("RGB",(80,80),"red").save(asset)
        source=DOC.replace("@duration 1s\n\n> 打开","@duration 1s\n@visual image\n@source assets/cover.png\n\n> 打开")
        self.replace(source)
        edit={**self.proposal(), "base":revision(source)}
        self.changes.write_text(json.dumps(edit),encoding="utf-8")
        target=self.root/"handoff"
        (target/"assets").mkdir(parents=True)
        for path in [self.file,asset,self.changes]:
            (target/path.relative_to(self.root)).write_bytes(path.read_bytes())
        target_file=target/self.file.name
        self.assertEqual(self.command("patch",target_file,target/self.changes.name,"--apply")[0],0)
        code,out,_=self.command("render",target_file,"--height",360,"-o",target/"film.mp4")
        self.assertEqual(code,0)
        self.assertEqual(json.loads(out)["frames"],48)
        self.assertEqual(self.file.read_text(),source)
