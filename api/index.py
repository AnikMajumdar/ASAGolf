"""Vercel entrypoint for the ASA Golf API: the same FastAPI app that `python -m asa_golf.api` runs locally.

Vercel installs this project with `uv sync --no-dev --no-editable`, so `asa_golf` imports from the function's
environment. Every setting comes from environment variables (docs/deployment.md, docs/operations.md).
"""

from asa_golf.api.app import app

__all__ = ["app"]
