"""Wording helpers for messages."""


def count(number: int, noun: str) -> str:
    """``count(1, "gap")`` is "1 gap" and ``count(2, "gap")`` is "2 gaps"."""
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
