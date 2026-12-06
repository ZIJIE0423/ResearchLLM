"""Local preview server for the GitHub Pages build.

Mirrors GitHub Pages behaviour: serves the site under /ResearchLLM/ and falls
back to index.html (like 404.html) for client-side routes. Local verification
only; not part of the deployed application.
"""
from __future__ import annotations

import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
BASE = "/ResearchLLM/"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def translate_path(self, path: str) -> str:
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith(BASE):
            clean = clean[len(BASE):]
        elif clean in ("/", ""):
            clean = "index.html"
        target = (DIST / clean.lstrip("/")).resolve()
        if target.is_dir():
            target = target / "index.html"
        if target.exists():
            return str(target)
        return str(DIST / "index.html")

    def do_GET(self) -> None:
        super().do_GET()

    def log_message(self, *args) -> None:
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8091
    print(f"Serving {DIST} at http://127.0.0.1:{port}{BASE}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
