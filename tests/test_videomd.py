import base64
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch as mock

from PIL import Image
from videomd import Film, Shot, compile_md, draft, patch, revision
from videomd import author, paint
from videomd.spec import describe, shot_md
from videomd.render import render, preview, asset
from videomd.studio import Project

SAMPLE = """# 音画测试
@fps 24
@music dawn

## 第一幕 {#one}
@duration 0.55s
@visual ride

> 出发。

## 第二幕 {#two}
@duration 0.625s
@visual code

```python
## ignore {#not-a-shot}
@something
> this is code
```

> 到达。
"""


def edit(text, field, value, ident="two"):
    return dict(base=revision(text),changes=[dict(id=ident,field=field,value=value)])


class SpecTests(unittest.TestCase):
    def test_directives_and_fences(self):
        info = describe(SAMPLE)
        self.assertEqual(info["timeline"][1],dict(id="two",start=13,frames=15))
        self.assertEqual(len(info["film"]["shots"]),2)
        self.assertIn("@something", info["film"]["shots"][1]["body"])
        self.assertEqual(info["lines"],[5,11])

    def test_invalid(self):
        for source in [SAMPLE.replace("#two","#one"), SAMPLE.replace("@fps","@framerate"),
                       SAMPLE+"\n```",SAMPLE.replace("0.55s","nan"), SAMPLE.replace("@fps 24","@fps 12"),
                       SAMPLE.replace("@visual code","@visual image"), SAMPLE.replace("@duration","@title")]:
            with self.subTest(text=source), self.assertRaises(ValueError):
                compile_md(source)

    def test_roundtrip_patch(self):
        request = edit(SAMPLE,"caption","再出发。")
        changed = patch(SAMPLE,request)
        self.assertEqual(changed.split("## 第二幕")[0],SAMPLE.split("## 第二幕")[0])
        self.assertEqual(compile_md(changed).shots[1].caption,"再出发。")
        with self.assertRaises(ValueError):
            patch(changed,request)

    def test_reject_injected_directive(self):
        for field,value in [("caption","文字\n@voice remote"),("title","X\n## x {#bad}"),
                            ("duration",-2),("id","other")]:
            with self.assertRaises(ValueError):
                patch(SAMPLE,edit(SAMPLE,field,value))

    def test_draft(self):
        self.assertEqual(len(compile_md(draft("一段话。\n第二段。")).shots),2)

    def test_serialization(self):
        film=compile_md(SAMPLE)
        self.assertEqual(film,Film.model_validate_json(film.model_dump_json()))
        self.assertEqual(compile_md("# 新片\n"+shot_md(film.shots[1])).shots[0],film.shots[1])

    def test_examples(self):
        for path in Path("examples").glob("*.video.md"):
            film=compile_md(path.read_text(encoding="utf-8"))
            for s in film.shots:
                for wh in [(360,640),(640,360),(360,360)]:
                    self.assertEqual(paint.frame(s,wh,.5).size,wh)

    def test_ai_proposal(self):
        sample=edit(SAMPLE,"duration",3.5)
        with mock.object(author,"call",return_value=dict(choices=[dict(message=dict(content=json.dumps(sample)))])), \
             mock.dict("os.environ",VIDEOMD_MODEL="fake"):
            result=author.propose(SAMPLE,"extend shot")
            self.assertEqual(compile_md(result["text"]).shots[1].duration,3.5)
            self.assertIn("+@duration 3.5s",result["diff"])


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.file=self.root/"demo.video.md"
        self.file.write_text(SAMPLE,encoding="utf-8")
        self.studio=Project(self.file)

    def test_versions(self):
        req=dict(base=revision(SAMPLE),text=SAMPLE.replace("到达","结束"))
        self.studio.api("save",req)
        with self.assertRaises(ValueError):
            self.studio.api("save",req)
        key=self.studio.api("history",{})[0]["base"]
        old=self.studio.api("restore",dict(base=key,text=req["text"]))
        self.assertEqual(old["text"],SAMPLE)
        self.assertEqual(self.file.read_text(encoding="utf-8"),req["text"])

    def test_no_external_asset(self):
        with self.assertRaises(ValueError):
            asset(self.root,"assets/../demo.video.md")
        with self.assertRaises(ValueError):
            Shot(id="x",title="demo",duration=2,source="https://invalid",visual="video")
        with self.assertRaises(ValueError):
            self.studio.upload("test.html",io.BytesIO(b"x"),1)

    def test_no_implicit_tts(self):
        film=compile_md(SAMPLE.replace("@visual ride","@voice test"))
        with self.assertRaises(ValueError):
            render(film,self.root,self.root/"x.mp4")

    def test_ai_image(self):
        buf=io.BytesIO()
        Image.new("RGB",(16,16),"red").save(buf,format="PNG")
        fake={"data":[{"b64_json":base64.b64encode(buf.getvalue()).decode()}]}
        with mock.object(author,"call",return_value=fake),mock.dict("os.environ",VIDEOMD_IMAGE_MODEL="fake"):
            source=author.illustrate(SAMPLE,self.root,"one","red")
        shot=compile_md(source).shots[0]
        self.assertEqual(shot.visual,"image")
        self.assertEqual(preview(shot,self.root,(360,640),.3,24).getpixel((0,0)),(255,0,0))

    def test_cancel(self):
        out=self.root/"stop.mp4"
        with self.assertRaises(InterruptedError):
            render(compile_md(SAMPLE),self.root,out,cancelled=lambda:True)
        self.assertFalse(out.exists())

    def test_real_render_and_local_change(self):
        out=self.root/"film.mp4"
        def build(text):
            return render(compile_md(text),self.root,out,height=360)
        first=build(SAMPLE)
        self.assertEqual(first["frames"],28)
        self.assertEqual(first["streams"][0]["codec_name"],"h264")
        self.assertEqual(first["streams"][1]["codec_name"],"aac")
        self.assertIn("00:00:00,542 --> 00:00:01,167",out.with_suffix(".srt").read_text(encoding="utf-8"))
        second=build(patch(SAMPLE,edit(SAMPLE,"caption","新终点")))
        self.assertEqual(second["reused"],["one"])
        self.assertNotEqual(first["clips"]["two"],second["clips"]["two"])
        self.assertEqual(build(SAMPLE)["reused"],["one","two"])

    def test_local_image_video_and_sound(self):
        folder=self.root/"assets"
        folder.mkdir()
        im=folder/"still.png"
        Image.new("RGB",(180,220),"green").save(im)
        with wave.open(str(folder/"sample.wav"),"wb") as f:
            f.setparams((1,2,48000,0,"NONE","NONE"))
            f.writeframes(b"\x02\x01"*9600)
        a=Shot(id="a",title="a",duration=.5,visual="image",source="assets/still.png",audio="assets/sample.wav")
        film=Film(title="A",shots=[a],aspect="9:16",fps=30)
        first=render(film,self.root,folder/"test.mp4",height=360)
        self.assertEqual(first["size"],(360,640))
        b=Shot(id="b",title="b",duration=.9,visual="video",source="assets/test.mp4")
        self.assertEqual(preview(b,self.root,(360,360),.83,30).size,(360,360))
        report=render(Film(title="B",shots=[b],music="assets/sample.wav"),self.root,self.root/"b.mp4",height=360)
        self.assertEqual(report["frames"],22)
        Image.new("RGB",(160,240),"red").save(im)
        second=render(film,self.root,self.root/"second.mp4",height=360)
        self.assertFalse(second["reused"])


if __name__=="__main__":
    unittest.main()
