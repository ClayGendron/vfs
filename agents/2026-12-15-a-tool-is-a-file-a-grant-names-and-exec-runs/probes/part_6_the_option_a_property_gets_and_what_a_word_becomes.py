"""The option spelling a property's name gets, and what one word becomes for each type of property.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_6_the_option_a_property_gets_and_what_a_word_becomes.py

It prototypes two small rules of part 6 and prints what they give. Nothing is asserted: the output is
the finding. The first rule turns a property's name into one lowercase option spelling and drops a
spelling two names would share. The second reads one word as an integer or a number by JSON's grammar.
It also prints the schema Pydantic gives the shapes the binding table names, and what ``dev`` does
with a line's standard input for a command inside a loop that reads it.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from vfs import AsyncVirtualFileSystem, Authority, Principal

ANN = Authority.of(Principal("ann"))
BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
INTEGER = re.compile(r"-?(0|[1-9][0-9]*)\Z")
NUMBER = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?\Z")
USABLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
RESERVED = frozenset({"help", "json"})


def alias(name: str) -> str:
    """One lowercase spelling with hyphens: split camel case and acronyms, and turn underscores to hyphens."""
    return BOUNDARY.sub("-", name).replace("_", "-").lower()


def spellings(properties: dict[str, str]) -> dict[str, list[str]]:
    """The options each property answers to: its exact name always, and its alias unless another claims it."""
    claims: dict[str, list[str]] = {}
    for name, kind in properties.items():
        if name in RESERVED or not USABLE.match(name):
            continue
        claims.setdefault(name, []).append(name)
        if kind == "boolean":
            claims.setdefault(f"no-{name}", []).append(name)
    exact = set(claims)
    generated: dict[str, list[str]] = {}
    for name, kind in properties.items():
        if name in RESERVED or not USABLE.match(name):
            continue
        made = alias(name)
        if made != name:
            generated.setdefault(made, []).append(name)
            if kind == "boolean":
                generated.setdefault(f"no-{made}", []).append(name)
    result: dict[str, list[str]] = {name: [] for name in properties}
    for spelling, owners in claims.items():
        if not spelling.startswith("no-") or spelling in properties:
            result[owners[0]].append(f"--{spelling}")
    for spelling, owners in generated.items():
        if spelling in exact or len(set(owners)) > 1 or spelling.startswith("no-"):
            continue
        result[owners[0]].append(f"--{spelling}")
    return result


def as_integer(word: str) -> str:
    return repr(int(word)) if INTEGER.match(word) else "refused"


def as_number(word: str) -> str:
    if not NUMBER.match(word):
        return "refused"
    if INTEGER.match(word):
        return repr(int(word))
    value = float(word)
    return "refused: not finite" if value in (float("inf"), float("-inf")) else repr(value)


class Target(BaseModel):
    name: str


def schema_shapes() -> None:
    print("## The schema Pydantic gives each shape the binding table names\n")
    model = create_model(
        "Arguments",
        __config__=ConfigDict(extra="forbid"),
        text=(str, ...),
        blob=(Annotated[bytes, Field(json_schema_extra={"contentEncoding": "base64"})], ...),
        count=(int, 1),
        ratio=(float, 1.0),
        dry_run=(bool, False),
        mode=(Literal["fast", "slow"], "fast"),
        level=(Literal[1, 2], 1),
        tags=(list[str], []),
        targets=(list[Target], []),
        target=(Target | None, None),
        either=(int | str, 0),
        labels=(dict[str, str], {}),
    )
    schema = model.model_json_schema()
    for name, prop in schema["properties"].items():
        shown = {key: value for key, value in prop.items() if key not in ("title", "default")}
        print(f"- `{name}`: {json.dumps(shown, sort_keys=True)}")
    print(f"- `$defs` holds: {sorted(schema.get('$defs', {}))}")
    print(f"- `required`: {schema.get('required')}\n")


async def a_loop_that_reads() -> None:
    print("## What a command inside a loop that reads standard input is handed on `dev`\n")
    fs = AsyncVirtualFileSystem()
    try:
        for text in (
            "printf 'a\\nb\\n' | while read f; do echo got $f; done",
            "printf 'a\\nb\\nc\\n' | while read f; do echo got $f; cat; done",
            "printf 'a\\nb\\n' | { read f; echo first $f; cat; }",
        ):
            run = await fs.cli(text, authority=ANN)
            print(f"- `{text}`: exit_code={run.exit_code}, stdout={run.stdout!r}")
    finally:
        await fs.close()
    print()


def main() -> None:
    print("## The option spelling of a property's name\n")
    for name in ("text", "max_count", "maxCount", "HTTPStatus", "dryRun", "a1B2", "x_y_z", "URL", "getURLFor", "naïve"):
        print(f"- `{name}`: `--{alias(name)}`, usable as an option: {bool(USABLE.match(name))}")
    print()
    print("## Which options each property answers to, where two names would share one\n")
    for properties in (
        {"max_count": "integer", "text": "string"},
        {"max_count": "integer", "maxCount": "integer"},
        {"max-count": "integer", "maxCount": "integer"},
        {"cache": "boolean", "no_cache": "boolean"},
        {"dryRun": "boolean", "help": "boolean", "json": "string"},
    ):
        print(f"- {properties}: {spellings(properties)}")
    print()
    print("## What one word becomes\n")
    for word in (
        "7",
        "-7",
        "9007199254740993",
        "007",
        "+7",
        "7.0",
        "1e2",
        "0.5",
        "-0",
        "NaN",
        "Infinity",
        "1e309",
        ".5",
        "5.",
        "0x10",
        "",
    ):
        print(f"- `{word}`: as an integer {as_integer(word)}; as a number {as_number(word)}")
    print()
    schema_shapes()
    asyncio.run(a_loop_that_reads())


if __name__ == "__main__":
    main()
