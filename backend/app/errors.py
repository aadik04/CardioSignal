"""Errors raised by the service layer and their HTTP meaning."""

from __future__ import annotations


class NotFoundError(LookupError):
    """The requested object does not exist (404)."""


class ConflictError(RuntimeError):
    """The request contradicts the current state (409)."""
