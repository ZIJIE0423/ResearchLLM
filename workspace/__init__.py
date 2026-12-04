"""Local FastAPI workspace backend; import ``workspace.app:app`` for ASGI servers."""
from .app import create_app

__all__ = ["create_app"]
