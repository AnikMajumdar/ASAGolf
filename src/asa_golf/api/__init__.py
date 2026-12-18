"""Read-only HTTP API over the analytics engine. See `asa_golf.api.app`."""

from .app import create_app

__all__ = ["create_app"]
