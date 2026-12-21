"""Run after installing the package: python examples/program.py > chart.video.md"""
from videomd import Film, Shot, to_markdown

chapters = [
    ("首次导出", "复用 0\n重绘 4"),
    ("只改第二个镜头", "复用 3\n重绘 1"),
    ("再次导出", "复用 4\n重绘 0"),
]
movie = Film(
    title="镜头缓存实验",
    music="dawn",
    shots=[
        Shot(id=f"case{i}", title=name, duration=3, visual="bars", body=chart)
        for i, (name, chart) in enumerate(chapters)
    ],
)
print(to_markdown(movie), end="")
