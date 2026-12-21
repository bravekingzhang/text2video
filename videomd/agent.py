"""Pure MCP tools: no shell, no file access or API credentials."""
from typing import Any
from . import draft, patch
from .author import diff
from .spec import Edit, Film, describe


def serve():
    from mcp.server.fastmcp import FastMCP
    mcp = FastMCP("Video Markdown")

    @mcp.tool()
    def video_draft(text: str) -> str:
        """Create a rough cut from paragraphs, returning Markdown."""
        return draft(text)

    @mcp.tool()
    def video_schema() -> dict[str, Any]:
        """Return JSON schemas for VideoSpec and revision-checked edits."""
        return dict(film=Film.model_json_schema(),edit=Edit.model_json_schema())

    @mcp.tool()
    def video_compile(markdown: str) -> dict[str, Any]:
        """Validate Markdown and inspect its timeline, revision and stable ids."""
        return describe(markdown)

    @mcp.tool()
    def video_patch(markdown: str, edit: dict) -> dict[str, Any]:
        """Return updated source and a unified diff for human review."""
        new = patch(markdown,edit)
        return dict(markdown=new,diff=diff(markdown,new),result=describe(new))

    mcp.run(transport="stdio")
