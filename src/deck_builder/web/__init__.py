"""Web UI backend package (FastAPI app, session manager, and static tabletop client)."""

from deck_builder.web.app import create_app

__all__ = ["create_app"]
