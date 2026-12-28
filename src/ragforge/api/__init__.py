"""RAGForge AI FastAPI REST API and bundled static Web Form UI package."""

from __future__ import annotations

from ragforge.api.app import DEFAULT_STATIC_DIR, create_app

__all__ = ["DEFAULT_STATIC_DIR", "create_app"]
