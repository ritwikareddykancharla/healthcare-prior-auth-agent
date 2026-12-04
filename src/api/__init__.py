"""FastAPI REST API for Prior-Authorization Adjudication, HITL Queue, and Traces."""

from src.api.main import app, create_app

__all__ = ["app", "create_app"]
