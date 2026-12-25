"""Format a chain of exceptions with no message, and print what is left, beside what the standard library prints.

Run: timeout 60 uv run python <this file>
"""

from __future__ import annotations

import logging
import traceback

from pydantic import BaseModel

PLANTED = "planted-secret-7c2b91f0"


def type_name(exc: BaseException) -> str:
    kind = type(exc)
    return kind.__qualname__ if kind.__module__ in ("builtins", "__main__") else f"{kind.__module__}.{kind.__qualname__}"


def failure_trace(exc: BaseException) -> str:
    parts: list[str] = []
    seen: set[int] = set()
    link: BaseException | None = exc
    while link is not None and id(link) not in seen and len(parts) < 16:
        seen.add(id(link))
        name = type_name(link)
        if isinstance(link, BaseExceptionGroup):
            name += " of " + ", ".join(type_name(inner) for inner in link.exceptions[:16])
        parts.append("".join(traceback.format_tb(link.__traceback__)) + name)
        link = link.__cause__ or (None if link.__suppress_context__ else link.__context__)
    return "\nraised while handling:\n".join(parts)


class Note(BaseModel):
    count: int


def chained(text: str) -> None:
    try:
        Note.model_validate({"count": text})
    except ValueError as exc:
        exc.add_note(f"note: {text}")
        raise RuntimeError(f"no note in {text}") from exc


def grouped(text: str) -> None:
    raise ExceptionGroup(f"many {text}", [ValueError(text), KeyError(text)])


for made in (chained, grouped):
    try:
        made(PLANTED)
    except Exception as exc:  # noqa: BLE001
        whole = traceback.format_exc()
        kept = failure_trace(exc)
        by_logging = logging.Formatter().formatException((type(exc), exc, exc.__traceback__))
        print(f"### {made.__name__}\n")
        print(f"- the standard library's text holds the planted text {whole.count(PLANTED)} times, logging's {by_logging.count(PLANTED)}")
        print(f"- the text with no words holds it {kept.count(PLANTED)} times:\n\n```\n{kept}\n```\n")
