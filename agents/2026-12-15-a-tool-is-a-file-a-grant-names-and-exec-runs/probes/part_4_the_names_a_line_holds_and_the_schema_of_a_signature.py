"""Which names a line already holds, and what a function's signature gives as a schema and a manual.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_4_the_names_a_line_holds_and_the_schema_of_a_signature.py

It reads ``dev`` as it is and builds nothing of the tool work. Nothing is asserted: the output is
the finding. The questions are the ones part 4's sections "What the code does today" and "Decisions"
rest on: which tables hold the command words a line runs itself, and which of them Python can read;
what the installed Pydantic builds from a function's resolved hints, in what order, with which
required names and defaults; what a ``bytes`` argument and an ``Annotated`` description become; what
the raw annotations are under postponed evaluation; what ``inspect.cleandoc`` does to a docstring;
and how a plain function, an ``async`` one, a callable object and an async generator are told apart.
"""

from __future__ import annotations

import inspect
import json
import typing
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from vfs.native import extension
from vfs.paths import MAX_SEGMENT_LENGTH
from vfs.shell.manuals import SPELLINGS
from vfs.shell.programs import PROGRAMS
from vfs.shell.unavailable import REFUSED_PROGRAMS, UNKNOWN_PROGRAMS


class Target(BaseModel):
    """Where a report is published."""

    site: str
    draft: bool = False


def publish(
    title: str,
    target: Target,
    body: bytes,
    tags: list[str],
    level: Literal["low", "high"] = "low",
    retries: Annotated[int, Field(ge=0, le=5, description="How many times to try again.")] = 2,
    note: str | None = None,
) -> dict[str, int]:
    """Publish a report.

    The report is rendered and sent to the target. A second
    paragraph is kept as written.
    """
    return {"sent": 1}


async def fetch(url: str) -> str:
    """Fetch one page."""
    return url


async def stream(url: str) -> Any:
    yield url


class Callable_:
    async def __call__(self, text: str) -> int:
        return len(text)


def schema_of(function: Any) -> dict[str, Any]:
    """The JSON schema Pydantic builds from *function*'s resolved hints, one field an argument."""
    hints = typing.get_type_hints(function, include_extras=True)
    fields: dict[str, Any] = {}
    for name, parameter in inspect.signature(function).parameters.items():
        default = ... if parameter.default is inspect.Parameter.empty else parameter.default
        fields[name] = (hints[name], default)
    model = create_model(function.__name__, __config__=ConfigDict(extra="forbid"), **fields)
    return model.model_json_schema()


def main() -> None:
    native = extension()
    print("## The tables that hold a line's own command words\n")
    print(f"- the library's programs, `extension().SHELL_PROGRAMS`: {len(native.SHELL_PROGRAMS)} names")
    print(f"- the host's programs, `vfs.shell.programs.PROGRAMS`: {sorted(PROGRAMS)}")
    print(f"- the short spellings, `vfs.shell.manuals.SPELLINGS`: {dict(SPELLINGS)}")
    print(f"- the refused programs, `REFUSED_PROGRAMS`: {sorted(REFUSED_PROGRAMS)}")
    print(f"- the names with a hint and no program, `UNKNOWN_PROGRAMS`: {len(UNKNOWN_PROGRAMS)} names")
    for name in ("jq", "python3", "git", "awk", "bash", "sh"):
        where = [
            label
            for label, table in (
                ("library", native.SHELL_PROGRAMS),
                ("host", PROGRAMS),
                ("refused", REFUSED_PROGRAMS),
                ("hint", UNKNOWN_PROGRAMS),
            )
            if name in table
        ]
        print(f"- `{name}` is in: {where or 'no table Python reads'}")
    exported = sorted(name for name in dir(native) if name.startswith("SHELL_"))
    print(f"- what the extension exports about the shell: {exported}")
    print(f"- the longest path segment, `MAX_SEGMENT_LENGTH`: {MAX_SEGMENT_LENGTH} bytes")

    print("\n## What Pydantic builds from a signature\n")
    schema = schema_of(publish)
    print(f"- the properties, in order: {list(schema['properties'])}")
    print(f"- required: {schema['required']}")
    for name in ("body", "tags", "level", "retries", "note", "target"):
        print(f"- `{name}`: {json.dumps(schema['properties'][name], sort_keys=True)}")
    print(f"- `$defs`: {sorted(schema.get('$defs', {}))}")
    print(f"- additionalProperties: {schema.get('additionalProperties')}")
    print(f"- the schema as compact JSON is {len(json.dumps(schema, separators=(',', ':')).encode())} bytes")
    print(f"- the raw annotation of `title` under postponed evaluation: {publish.__annotations__['title']!r}")
    print(f"- the resolved hint of `title`: {typing.get_type_hints(publish)['title']!r}")
    print(f"- the return hint: {typing.get_type_hints(publish)['return']!r}")

    print("\n## What `inspect.cleandoc` does to a docstring\n")
    print(f"- as written: {publish.__doc__!r}")
    print(f"- cleaned: {inspect.cleandoc(publish.__doc__ or '')!r}")

    print("\n## How four kinds of callable are told apart\n")
    for label, thing in (("a plain function", publish), ("an async function", fetch), ("an async generator", stream)):
        print(
            f"- {label}: iscoroutinefunction={inspect.iscoroutinefunction(thing)}, "
            f"isasyncgenfunction={inspect.isasyncgenfunction(thing)}"
        )
    thing = Callable_()
    print(
        f"- an object whose `__call__` is async: iscoroutinefunction of the object="
        f"{inspect.iscoroutinefunction(thing)}, of its `__call__`={inspect.iscoroutinefunction(thing.__call__)}"
    )


if __name__ == "__main__":
    main()
