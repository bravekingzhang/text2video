"""Run the local Video Markdown editor. See legacy_app.py for the v1 server."""
from pathlib import Path
from videomd.studio import serve

if __name__ == "__main__":
    serve(Path("movie.video.md"), 5001)
