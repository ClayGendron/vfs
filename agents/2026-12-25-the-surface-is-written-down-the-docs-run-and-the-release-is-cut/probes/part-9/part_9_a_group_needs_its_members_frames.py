"""Fail inside a task group and print whether each text names the function that raised: the frames of the group alone, and with each member walked.

Run: timeout 120 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import textwrap
import traceback

PLANTED = "planted-secret-7c2b91f0"
FIRST = "Traceback (most recent call last; each exception's message is left out):\n"
LINKS = 16
FRAMES = 64


def type_name(exc: BaseException) -> str:
    kind = type(exc)
    return kind.__qualname__ if kind.__module__ in ("builtins", "__main__") else f"{kind.__module__}.{kind.__qualname__}"


def failure_name(exc: BaseException) -> str:
    name = type_name(exc)
    if isinstance(exc, BaseExceptionGroup):
        name += " of " + ", ".join(type_name(inner) for inner in exc.exceptions[:16])
    return name


def failure_trace(exc: BaseException, *, members: bool) -> str:
    seen: set[int] = set()

    def walk(link: BaseException | None) -> str:
        parts: list[str] = []
        while link is not None and id(link) not in seen and len(seen) < LINKS:
            seen.add(id(link))
            text = "".join(traceback.format_tb(link.__traceback__, limit=-FRAMES)) + failure_name(link)
            if members and isinstance(link, BaseExceptionGroup):
                for inner in link.exceptions[:16]:
                    if told := walk(inner):
                        text += "\n  a member of the group:\n" + textwrap.indent(told, "  ")
            parts.append(text)
            link = link.__cause__ or (None if link.__suppress_context__ else link.__context__)
        return "\nraised while handling:\n".join(parts)

    return FIRST + walk(exc)


async def the_task_that_fails(text: str) -> None:
    try:
        int(text)
    except ValueError as exc:
        raise RuntimeError(f"no number in {text}") from exc


async def the_other_task(text: str) -> None:
    raise KeyError(text)


async def flat() -> None:
    async with asyncio.TaskGroup() as group:
        group.create_task(the_task_that_fails(PLANTED))


async def nested() -> None:
    async def inner() -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(the_task_that_fails(PLANTED))
            group.create_task(the_other_task(PLANTED))

    async with asyncio.TaskGroup() as group:
        group.create_task(inner())


async def wide() -> None:
    async with asyncio.TaskGroup() as group:
        for _ in range(100):
            group.create_task(the_other_task(PLANTED))


async def deep() -> None:
    made: BaseException = ValueError(PLANTED)
    for _ in range(100):
        made = ExceptionGroup(PLANTED, [made])  # ty: ignore[invalid-argument-type]
    raise made


async def cyclic() -> None:
    held = ValueError(PLANTED)
    group = ExceptionGroup(PLANTED, [held])
    held.__cause__ = group
    raise group


class Mute(Exception):
    def __str__(self) -> str:
        raise RuntimeError("no words")


async def mute() -> None:
    str(Mute())


for case in (flat, nested, wide, deep, cyclic, mute):
    try:
        asyncio.run(case())
    except Exception as exc:  # noqa: BLE001
        print(f"### {case.__name__}\n")
        for label, text in (
            ("the standard library", traceback.format_exc()),
            ("the group's own frames", failure_trace(exc, members=False)),
            ("each member walked", failure_trace(exc, members=True)),
        ):
            raised = [name for name in ("the_task_that_fails", "the_other_task", "__str__") if f"in {name}" in text]
            words = text.count(PLANTED) + text.count(": no words")
            print(f"- {label}: {len(text)} characters, words of an exception {words} times, functions named {raised}")
        if case in (nested, mute):
            print(f"\n```\n{failure_trace(exc, members=True)}\n```")
        print()
