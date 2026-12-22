"""What the three `sed` probes share: `sed` taken out of the shell and given to wasiverse, in one process.

It is no probe and prints nothing. `without_the_shells_sed` drops `sed` from the shell's two tables of names, as
taking it out of the crate would, so a line finds `/bin/sed` on PATH and starts it by one `exec`. `file_system`
answers a file system whose `/bin/sed` is wasiverse's word. The files a run reaches are those of part 4's
prototype, a sketch of its decisions over vfs's verbs. Nothing in the tree is changed.
"""

from __future__ import annotations

import asyncio
import dataclasses
from types import MappingProxyType
from typing import Any

import wasiverse
from wasiverse import Mount

import vfs.catalogue
import vfs.shell.host
import vfs.tools
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage
from vfs.catalogue import Catalogue, ExecStreams, ShippedWord, shipped_catalogue
from vfs.models.version import measure_text
from vfs.paths import Path
from vfs.results import Run

_run = asyncio.run
asyncio.run = lambda coroutine: coroutine.close()  # the prototype runs itself as it is imported
import a_prototype_write_half_over_vfs_verbs as part_4  # noqa: E402

asyncio.run = _run
SYSTEM, ANN = Authority.system(), part_4.ANN
LIMITS = {"max_fuel": 20_000_000_000, "timeout_s": 30, "max_file_calls": 10_240_000, "max_output_bytes": 16 << 20}
RUNS: list[dict[str, Any]] = []  # one for each run of wasiverse's sed: its words, its verbs, its fuel, its refusals

asyncio.run(AsyncVirtualFileSystem().cli("true", authority=ANN))  # the shell's engine first


class As:
    """A router whose every verb is called as *who*, since the prototype names one caller of its own."""

    def __init__(self, router: Any, who: Authority) -> None:
        self.router, self.who = router, who

    def __getattr__(self, verb: str) -> Any:
        return lambda *args, **kw: getattr(self.router, verb)(*args, **{**kw, "authority": self.who})


_library, _sets, _shipped = vfs.shell.host.library_programs, vfs.tools._native_shell_sets, vfs.catalogue._exec_shipped


async def _exec_shipped(word: ShippedWord, **kw: Any) -> ExecStreams:
    """Spec 5's own function, handed a `run_word` that sends `sed` to wasiverse."""
    runtime, who = kw["runtime"], kw["call_template"]["authority"]
    past = getattr(runtime.fs, "_fs", None)

    async def run_word(w: ShippedWord, words: Any, stdin: Any, cwd: Any, env: Any) -> ExecStreams:
        files = part_4.Files(As(runtime.fs, who), windows=As(past, who) if past is not None else None)
        done = await wasiverse.run_async(
            w.name, list(words), mounts=[Mount(files, "/", writable=True)], cwd=str(cwd), stdin=stdin,
            env={k: v for k, v in (env or {}).items() if k != "PWD"}, **LIMITS,
        )
        RUNS.append({"words": words, "verbs": files.verbs, "fuel": done.fuel_used, "refused": files.refusals,
                     "peak": done.peak_memory_bytes, "stopped": done.stopped})
        writes = tuple((n, b) for n, b in ((1, done.stdout), (2, done.stderr)) if b)
        text = [b.decode(errors="replace") for b in (done.stdout, done.stderr)]
        code = 137 if done.stopped else done.exit_code
        return ExecStreams(writes, Run(ops=("exec",), stdout=text[0], stderr=text[1], exit_code=code))

    return await _shipped(word, **({**kw, "runtime": dataclasses.replace(runtime, run_word=run_word)}
                                   if word.name == "sed" else kw))


def without_the_shells_sed(gone: bool = True) -> None:
    """Take `sed` out of the shell's tables, or put it back."""
    def sets() -> Any:
        builtins, keywords, library = _sets()
        return builtins, keywords, library - {"sed"}

    vfs.shell.host.library_programs = (lambda: [n for n in _library() if n != "sed"]) if gone else _library
    vfs.tools._native_shell_sets = sets if gone else _sets
    vfs.catalogue._exec_shipped = _exec_shipped if gone else _shipped
    shipped_catalogue.cache_clear()


def with_sed(base: Catalogue) -> Catalogue:
    text = wasiverse.manual("sed")
    entries = {**base.entries, "sed": ShippedWord("sed", Path("/bin/sed"), text, measure_text(text).content_hash)}
    names = tuple(sorted(entries))
    return Catalogue(MappingProxyType(entries), names, tuple(entries[n].face for n in names), base.tool_names)


def file_system(storage: Any = None, *, downloaded: bool = True, **kw: Any) -> AsyncVirtualFileSystem:
    """A file system whose `sed` is wasiverse's, or that has none where it was not downloaded."""
    without_the_shells_sed()
    fs = AsyncVirtualFileSystem(storage=storage or InMemoryStorage(), **kw)
    if downloaded:
        fs._catalogue = with_sed(fs._catalogue)
    return fs
