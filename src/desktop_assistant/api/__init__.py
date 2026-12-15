"""The local HTTP API: request pipeline, routes, documentation and transport."""

from __future__ import annotations

from desktop_assistant.api.app import API_VERSION, Application, Request, Response, Router
from desktop_assistant.api.errors import ApiError, error_body, from_exception
from desktop_assistant.api.server import ApiServer
from desktop_assistant.api.versions import CURRENT, VERSIONS

__all__ = [
    "API_VERSION",
    "CURRENT",
    "VERSIONS",
    "ApiError",
    "ApiServer",
    "Application",
    "Request",
    "Response",
    "Router",
    "error_body",
    "from_exception",
]
