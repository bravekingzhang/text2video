"""Console entry point for humans and coding agents."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import __version__, compile_md, draft, patch, revision
from . import author, to_markdown
from .spec import Film, Edit, describe
from .render import render


def show(data):
    print(json.dumps(data,ensure_ascii=False,indent=2))


def main():
    parser = argparse.ArgumentParser(prog="videomd")
    parser.add_argument("--version",action="version",version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("schema").add_argument("kind",choices=["film","edit"])
    sub.add_parser("mcp")
    for name in ("check","compile","format","render","patch","draft","ai","image","studio","diff"):
        p = sub.add_parser(name)
        p.add_argument("file",type=Path)
        if name=="studio":
            p.add_argument("--port",type=int,default=5001)
            p.add_argument("--desktop",action="store_true")
        if name=="diff":
            p.add_argument("other",type=Path)
        if name=="draft":
            p.add_argument("--ai",action="store_true")
        if name=="render":
            p.add_argument("-o","--output",type=Path,required=True)
            p.add_argument("--height",type=int,default=720)
            p.add_argument("--allow-tts",action="store_true")
        if name=="patch":
            p.add_argument("changes",type=Path)
        if name=="image":
            p.add_argument("id")
        if name in ("ai","image"):
            p.add_argument("instruction")
        if name in ("ai","image","patch"):
            p.add_argument("--apply",action="store_true")
    a = parser.parse_args()
    if a.cmd=="schema":
        return show((Film if a.kind=="film" else Edit).model_json_schema())
    if a.cmd=="mcp":
        from .agent import serve
        return serve()
    if a.cmd=="studio":
        from .studio import serve
        return serve(a.file,a.port,a.desktop)
    text = a.file.read_text(encoding="utf-8")
    if a.cmd=="format":
        data = json.loads(text)
        return print(to_markdown(Film.model_validate(data.get("film",data))),end="")
    if a.cmd=="draft":
        return print(author.storyboard(text) if a.ai else draft(text),end="")
    if a.cmd=="diff":
        return print(author.diff(text,a.other.read_text(encoding="utf-8")),end="")
    if a.cmd=="check":
        film = compile_md(text)
        return show(dict(valid=True, shots=len(film.shots),revision=revision(text)))
    if a.cmd=="compile":
        return show(describe(text))
    if a.cmd=="render":
        return show(render(compile_md(text),a.file.parent,a.output,height=a.height,
                           allow_tts=a.allow_tts,progress=lambda i,n,t: print(i,n,t,file=sys.stderr)))
    if a.cmd=="patch":
        new = patch(text,json.loads(a.changes.read_text(encoding="utf-8")))
    elif a.cmd=="ai":
        new = author.propose(text,a.instruction)["text"]
    else:
        new = author.illustrate(text,a.file.parent,a.id,a.instruction)
    print(author.diff(text,new),end="")
    if a.apply:
        author.save(a.file,new,revision(text))


def cli():
    try:
        main()
    except (ValueError,OSError,KeyError,IndexError,TypeError,subprocess.SubprocessError) as e:
        sys.exit(f"videomd: {e}")


if __name__=="__main__":
    cli()
