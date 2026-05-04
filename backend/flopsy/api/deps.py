"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import HTTPException, Request

from flopsy.app_services import AppServices
from flopsy.library import LibraryManager


def get_library(request: Request) -> LibraryManager:
    """Return the app-scoped LibraryManager."""
    return request.app.state.library


def get_services(request: Request) -> AppServices:
    """Return the app-scoped service container."""
    services = getattr(request.app.state, "services", None)
    if services is None:
        raise HTTPException(status_code=503, detail="Backend services are not initialized")
    return services
