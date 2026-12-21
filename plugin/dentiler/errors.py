"""Text of an error for the messages to the user (ARCH-006)."""

from __future__ import annotations


def error_text(error: BaseException) -> str:
    """The message of the error, or its type if it has none.

    kicad-python raises a bare ``AssertionError`` for some answers of KiCad;
    without this the user would read a message that ends after the colon.
    """
    text = str(error).strip()
    name = type(error).__name__
    return f"{name}: {text}" if text and isinstance(error, AssertionError) else text or name
