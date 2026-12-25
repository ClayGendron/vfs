"""Which places of an answer, a printed form and a line hold a principal's id today, and which are sentences.

Two principals with ids found nowhere else, a person and the service that acts for the person, make calls on an
in-memory store. Every string of every answer is searched for either id, and each place is printed once. The last
part lists what the source tree reads from a principal at all.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path as FsPath
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal

PERSON, HELPER, OTHER = "u-4821", "svc-77", "u-9000"
IDS = (PERSON, HELPER, OTHER)
SYSTEM = Authority.system()
CALLER = Authority.on_behalf_of({Principal(PERSON)}, actor=Principal(HELPER, kind="service"))
ALONE = Authority.of(Principal(PERSON))


def places(value: Any, at: str = "") -> set[str]:
    if isinstance(value, dict):
        return set().union(*(places(v, f"{at}.{re.sub('|'.join(IDS), '<id>', str(k))}") for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return set().union(*(places(v, f"{at}[]") for v in value))
    return {f"{at} = {value!r}"} if isinstance(value, str) and any(i in value for i in IDS) else set()


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    assert (await fs.mkdir("/p", authority=CALLER)).success and (await fs.mkdir("/shut", authority=SYSTEM)).success
    found: dict[str, list[str]] = {}

    def keep(call: str, answer: Any) -> None:
        dumped = answer.model_dump(mode="json") if hasattr(answer, "model_dump") else {"value": repr(answer)}
        kinds = [str(error.kind) for error in getattr(answer, "errors", [])]
        call = f"{call} [{', '.join(kinds) or 'done'}]"
        found[call] = sorted(places(dumped))
        text = [line for line in str(answer).splitlines() if any(i in line for i in IDS)]
        if text:
            found[call] += [f"str(): {line}" for line in text]

    keep("write", await fs.write(path="/p/a.txt", content="one", authority=CALLER))
    keep("edit", await fs.edit("/p/a.txt", old="one", new="two", authority=CALLER))
    for verb in ("stat", "ls", "read", "versions"):
        keep(verb, await getattr(fs, verb)("/p/a.txt", authority=CALLER))
    keep("grant to another", await fs.grant("/p", OTHER, "read", authority=SYSTEM))
    keep("grants", await fs.grants("/p", authority=SYSTEM))
    keep("revoke of no grant, own id", await fs.revoke("/p", PERSON, authority=ALONE))
    keep("revoke of no grant, own id, for a helper", await fs.revoke("/p", PERSON, authority=CALLER))
    keep("revoke of a refused id", await fs.revoke("/p", "*", authority=ALONE))
    keep("add_member", await fs.add_member("group:eng", PERSON, authority=SYSTEM))
    keep("add_member, a cycle", await fs.add_member("group:eng", "group:eng", authority=SYSTEM))
    keep("add_member by a person", await fs.add_member("group:eng", OTHER, authority=ALONE))
    keep("remove_member of no member", await fs.remove_member("group:eng", OTHER, authority=SYSTEM))
    await fs.write(path="/shut/b.txt", content="x", authority=SYSTEM)
    await fs.set_posture("/shut", "none", authority=SYSTEM)
    keep("read refused", await fs.read("/shut/b.txt", authority=CALLER))
    keep("write refused", await fs.write(path="/shut/b.txt", content="y", authority=CALLER))
    keep("write to a home of another", await fs.write(path="/home/u-1/x", content="y", authority=CALLER))
    for line in (
        "whoami",
        "ls -l /p",
        "versions /p/a.txt",
        "grants /p",
        f"revoke /p {PERSON}",
        "cat /shut/b.txt",
        "env",
    ):
        run = await fs.cli(line, authority=CALLER)
        held = [
            f"{name}: {row}"
            for name in ("stdout", "stderr")
            for row in str(getattr(run, name)).splitlines()
            if any(i in row for i in IDS)
        ]
        found[f"$ {line} [exit {run.exit_code}]"] = held
    one = await fs.session("t-1", authority=ALONE)
    two = await fs.session("t-1", audience=[PERSON, OTHER], actor=HELPER)
    try:
        await two.audience.remove_member(OTHER)
    except Exception as refused:  # a refusal is raised by the audience calls
        found["remove_member of an audience that leaves a twin"] = [f"{type(refused).__name__}: {refused}"]
    page = await fs.sessions(authority=SYSTEM)
    found["fs.sessions, as text"] = [line for line in repr(page).splitlines() if any(i in line for i in IDS)]
    found["repr(Principal)"] = [repr(Principal(PERSON))]
    assert one.owner_id == PERSON
    await fs.close()
    print("## Places that hold an id\n")
    for call, held in found.items():
        print(f"- {call}: {'none' if not held else ''}")
        for place in held:
            print(f"    - `{place}`")
    print("\n## Reads of `.sub` in `src/vfs`, by file\n")
    total = 0
    for file in sorted(FsPath("src/vfs").rglob("*.py")):
        hits = re.findall(r"\b(?:actor|principal|p|self|only|subject|s)\.sub\b(?!\()", file.read_text())
        total += len(hits)
        if hits:
            print(f"- {file}: {len(hits)}")
    print(f"- in all: {total}")


asyncio.run(main())
