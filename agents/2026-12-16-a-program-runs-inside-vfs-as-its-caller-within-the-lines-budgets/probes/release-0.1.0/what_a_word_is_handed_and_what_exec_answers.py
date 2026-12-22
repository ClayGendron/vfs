"""What the 23 words of six programs are handed by `exec` and a line, and what their ends become in a `Run`.

Run against wasiverse 0.1.0 from the package index and vfs at spec 5's head, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The probe changes nothing in the tree. It names a program on each added `ShippedWord` by a table beside it, and
replaces only `runtime.run_word`, so spec 5's own checks (schema arguments, the policies, `--help`) run before it.
The provider answers by path, with no budget and no session's guard. It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio
import dataclasses
import errno
from collections.abc import Iterable
from types import MappingProxyType

import wasiverse
from wasiverse import Mount, Stat

import vfs.catalogue
from vfs import AsyncVirtualFileSystem, Authority, Decision, InMemoryStorage, Principal, policy, tool
from vfs.catalogue import Catalogue, ExecStreams, ShippedWord, shipped_catalogue
from vfs.models.version import measure_text
from vfs.paths import Path
from vfs.results import Run
from vfs.steps import ExecStep
from vfs.tools import shipped_words

ANN, BOB = Authority.of(Principal("ann")), Authority.of(Principal("bob"))
asyncio.run(AsyncVirtualFileSystem().cli("true", authority=ANN))  # the shell's engine first
SERVED = frozenset({"awk", "jq", "perl", "utils", "sqlite3", "rg"})
PROGRAMS = {w: p.name for p in wasiverse.catalog() if p.name in SERVED for w in (p.name, *p.aliases)}
WORDS = tuple(w for w in PROGRAMS if w != "utils")  # the word that runs any other word of its program is withheld
CALLS: list[tuple[str, tuple[str, ...], bytes | None, str, dict[str, str]]] = []
REFUSED: list[tuple[str, str, str]] = []  # the verb, the path and the kind of each refused read or listing
FUEL = 3_000_000_000


class Verbs:
    """A path provider whose every call is one verb as the caller."""

    def __init__(self, fs: AsyncVirtualFileSystem, who: Authority) -> None:
        self.fs, self.who = fs, who

    def _raise(self, result: object, path: str) -> None:
        kinds = [str(error.kind) for error in result.errors]
        if not kinds:
            return
        if "not_found" in kinds[0]:
            raise FileNotFoundError(errno.ENOENT, "no", path)
        if "denied" in kinds[0] or "unauth" in kinds[0]:
            raise PermissionError(errno.EACCES, "no", path)
        raise OSError(errno.EIO, kinds[0])

    async def stat(self, path: str) -> Stat:
        if path == "/":
            return Stat("dir")
        result = await self.fs.stat(path, authority=self.who)
        self._raise(result, path)
        return Stat("dir" if result.rows[0].kind == "directory" else "file", size=result.rows[0].size_bytes or 0)

    async def list(self, path: str) -> list[tuple[str, str]]:
        result = await self.fs.ls(path, authority=self.who)
        REFUSED.extend(("ls", path, str(e.kind)) for e in result.errors)
        self._raise(result, path)
        return [(str(r.path).rsplit("/", 1)[-1], "dir" if r.kind == "directory" else "file") for r in result.rows]

    async def read(self, path: str) -> bytes:
        result = await self.fs.read(path, authority=self.who)
        REFUSED.extend(("read", path, str(e.kind)) for e in result.errors)
        self._raise(result, path)
        row = result.rows[0]
        return row.data if row.content is None else row.content.encode()

    async def write(self, path: str, data: bytes) -> None:
        self._raise(await self.fs.write(path=path, content=data.decode(), authority=self.who), path)

    async def mkdir(self, path: str) -> None:
        self._raise(await self.fs.mkdir(path, authority=self.who), path)

    async def remove(self, path: str) -> None:
        self._raise(await self.fs.delete(path, authority=self.who), path)

    rmdir = remove

    async def rename(self, old: str, new: str) -> None:
        self._raise(await self.fs.move(old, new, replace=True, authority=self.who), old)


_shipped = vfs.catalogue._exec_shipped


async def exec_shipped(word: ShippedWord, **kw: object) -> ExecStreams:
    """Spec 5's own function, handed a `run_word` that sends a word with a program to wasiverse."""
    if word.name not in PROGRAMS:
        return await _shipped(word, **kw)
    runtime, who = kw["runtime"], kw["call_template"]["authority"]

    async def run_word(w, words, stdin, cwd, env) -> ExecStreams:  # noqa: ANN001 - a probe
        handed = {k: v for k, v in (env or {}).items() if k != "PWD"}
        CALLS.append((w.name, words, stdin, str(cwd), handed))
        done = await wasiverse.run_async(
            w.name,
            list(words),
            mounts=[Mount(Verbs(runtime.fs, who), "/", writable=True)],
            cwd=str(cwd),
            env=handed,
            stdin=stdin,
            max_fuel=FUEL,
            max_output_bytes=1 << 20,
        )
        code = 137 if done.stopped else done.exit_code
        writes = tuple((n, b) for n, b in ((1, done.stdout), (2, done.stderr)) if b)
        text = [b.decode(errors="replace") for b in (done.stdout, done.stderr)]
        if done.stopped:
            print(f"   [stopped {done.stopped!r}, exit_code {done.exit_code}, truncated {done.truncated}]")
        return ExecStreams(writes, Run(ops=("exec",), stdout=text[0], stderr=text[1], exit_code=code))

    return await _shipped(word, **{**kw, "runtime": dataclasses.replace(runtime, run_word=run_word)})


def with_programs(base: Catalogue, words: Iterable[str] = WORDS) -> Catalogue:
    entries = dict(base.entries)
    for name in words:
        text = wasiverse.manual(name)
        entries[name] = ShippedWord(name, Path(f"/bin/{name}"), text, measure_text(text).content_hash)
    names = tuple(sorted(entries))
    return Catalogue(MappingProxyType(entries), names, tuple(entries[n].face for n in names), base.tool_names)


@policy
async def no_awk_for_ann(step: ExecStep) -> Decision:
    """Deny ann the program awk, however the call is made."""
    print(f"   [policy asked: {step.path} {step.args}]")
    denied = str(step.path) == "/bin/awk" and step.authority == ANN
    return Decision.deny("no awk") if denied else Decision.allow()


async def refusals(fs: AsyncVirtualFileSystem) -> None:
    """Which inputs `exec`'s own gate lets by and wasiverse then refuses with an exception."""
    mount = [Mount(Verbs(fs, ANN), "/")]
    cases = {
        "a word that is not UTF-8": {"args": ["\ud800"]},
        "a word with a NUL": {"args": ["a\0b"]},
        "-Xhost-results first": {"args": ["-Xhost-results"]},
        "-Xhost-results after a word": {"args": ["x", "-Xhost-results"]},
        "-Xhost-local-imports": {"args": ["-Xhost-local-imports"]},
        "env _PYTHON_X": {"env": {"_PYTHON_X": "1"}},
        "env PWD": {"env": {"PWD": "/"}},
        "env value not UTF-8": {"env": {"A": "\ud800"}},
        "cwd /usr/local/lib": {"cwd": "/usr/local/lib"},
        "cwd /gone": {"cwd": "/gone"},
    }
    for label, given in cases.items():
        given = {"args": [], **given}
        try:
            done = await wasiverse.run_async("rev", given.pop("args"), mounts=mount, **given)
            print(f"{label}: exit {done.exit_code} {done.stderr[:90]!r}")
        except Exception as error:
            print(f"{label}: {type(error).__name__}: {str(error)[:110]}")


async def show(fs: AsyncVirtualFileSystem, line: str, who: Authority = ANN, **more: object) -> Run:
    run = await fs.cli(line, authority=who, **more)
    out = run.stdout if len(run.stdout) < 500 else f"<{len(run.stdout)} characters>\n"
    print(f"$ {line}\n{out}{run.stderr[:400]}[exit {run.exit_code} {run.statuses} {[str(e.kind) for e in run.errors]}]")
    return run


async def main() -> None:
    vfs.catalogue._exec_shipped = exec_shipped
    fs = AsyncVirtualFileSystem()
    fs._catalogue = with_programs(fs._catalogue)
    system = Authority.system()
    print("== what is listed")
    print("shell words", len(shipped_words()), "| served words", len(WORDS), sorted(WORDS))
    print("bytes of their manuals:", sum(len(wasiverse.manual(w).encode()) for w in WORDS))
    print("held by both:", sorted(set(WORDS) & set(shipped_words())))
    print("entries of /bin:", len((await fs.ls("/bin", authority=ANN)).rows))
    row = (await fs.stat("/bin/jq", authority=ANN)).rows[0]
    print("stat:", row.kind, row.executable, row.can_read, row.can_write, row.size_bytes)
    for path, body in {
        "/work/names.txt": "alice\nbob\n",
        "/work/a.csv": "region,total\neast,3\nwest,4\n",
        "/work/s.sh": '#!/bin/bash\necho "$1" | rev\n',
    }.items():
        await fs.write(path=path, content=body, parents=True, authority=system)
    await fs.chmod("/work/s.sh", executable=True, authority=system)
    print("== lines")
    for line in (
        "cd /work; rev names.txt",
        "cat /work/names.txt | rev | sort | head -1",
        "echo '{\"a\": 41}' | jaq '.a + 1' | cat",
        "cd /work; awk -F, 'NR>1 {t += $2} END {print t}' a.csv | awk '{print $1 * 2}'",
        "cd /work; awk 'BEGIN { print \"x\" > \"out.txt\" }'; cat out.txt",
        "perl -e 'exit 3'; echo $?",
        "perl -e 'exit 300'; echo $?",
        "perl -e 'exit 1' && echo no || echo yes",
        "cd /work; A=1 perl -e 'print join(\"|\", @ARGV), \"|$ENV{A}|$ENV{HOME}|$ENV{PWD}\\n\"' 'a b' '*' ';' --help",
        "perl -e 'print \"out\\n\"; print STDERR \"err\\n\"' 2>/dev/null",
        "printf 'a\\nb\\n' | xargs -n1 rev",
        "find /work -name '*.txt' -exec md5sum {} \\;",
        "/work/s.sh abc",
        "bash -c 'echo abc | rev'",
        "sqlite3 :memory: 'select 6*7'",
        "rg -l alice /work",
        "x=$(echo abc | rev); echo \"<$x>\"",
        "echo ignored | jq --help | head -1",
        "jq -h | head -1",
        "type rev; command -v jq; which rev",
        "yes | head -2",
        "yes > /dev/null; echo $?",
        "timeout 0.3 awk 'BEGIN { while (1); }'; echo $?",
        "perl -e 'print chr(255), \"\\n\"' | wc -c",
        "node -v",
    ):
        await show(fs, line)
    print("== exec")
    CALLS.clear()
    run = await fs.exec("/bin/rev", ["names.txt"], cwd="/work", authority=ANN)
    print(repr(run.stdout), run.exit_code, CALLS[-1])
    run = await fs.exec("/bin/rev", stdin=b"abc\n", env={"PWD": "/x", "B": "2"}, authority=ANN)
    print(repr(run.stdout), run.exit_code, CALLS[-1])
    run = await fs.exec("/bin/rev", ["x"], cwd="/gone", authority=ANN)
    print(run.exit_code, repr(run.stderr), run.success)
    for label, given in (("word", {"args": ["\ud800"]}), ("env value", {"env": {"A": "\ud800"}}), ("cwd", {"cwd": "/\ud800"})):
        run = await fs.exec("/bin/grep", authority=ANN, **given)
        print(f"a shell word handed a {label} that is not UTF-8:", run.exit_code, repr(run.stderr[:80]), [e.message for e in run.errors][:1])
    run = await fs.exec("/bin/jq", arguments={"a": 1}, authority=ANN)
    print("arguments=:", run.exit_code, repr(run.stderr), [str(e.kind) for e in run.errors])
    run = await fs.exec("/bin/jq/x", authority=ANN)
    print("/bin/jq/x:", run.exit_code, [str(e.kind) for e in run.errors])
    print("== who sees it")
    anonymous = Authority.anonymous()
    for who, name in ((ANN, "ann"), (anonymous, "anonymous")):
        run = await fs.exec("/bin/rev", stdin=b"abc\n", authority=who)
        print(name, run.exit_code, repr(run.stdout), [str(e.kind) for e in run.errors])
    posture = await fs.set_posture("/bin/perl", "none", authority=system)
    print("posture none at /bin/perl:", posture.success, [str(e.kind) for e in posture.errors])
    print("grant to bob:", (await fs.grant("/bin/perl", "bob", "read", authority=system)).success)
    for who in (ANN, BOB):
        await show(fs, "perl -e 'print 1'; ls /bin | grep -c perl", who)
        run = await fs.exec("/bin/perl", ["-e", "print 1"], authority=who)
        print("exec:", run.exit_code, repr(run.stdout), [str(e.kind) for e in run.errors])
    fs.add_policy(no_awk_for_ann)
    for who in (ANN, BOB):
        await show(fs, "awk 'BEGIN { print 1 }'; echo x | awk --help | head -1", who)
        run = await fs.exec("/bin/awk", ["BEGIN { print 1 }"], authority=who)
        print("exec:", run.exit_code, repr(run.stdout), [str(e.kind) for e in run.errors])
    print("== a name an application registered")

    @tool(name="jq")
    def jq() -> str:
        """An application's own jq."""
        return "mine"

    other = AsyncVirtualFileSystem()
    try:
        other.add_tool(jq)
        print("add_tool of jq, as the tree stands: taken")
    except ValueError as error:
        print("add_tool of jq:", error)
    print("== one database, three starts: a tool named jq, then the programs, then no program")
    storage = InMemoryStorage()
    for label, programs in (("tool", False), ("programs", True), ("none", False)):
        kernel = AsyncVirtualFileSystem(storage=storage)
        if label == "tool":
            kernel.add_tool(jq)
        if programs:
            kernel._catalogue = with_programs(kernel._catalogue)
        listed = len((await kernel.ls("/bin", authority=ANN)).rows)
        text = (await kernel.read("/bin/jq", authority=ANN)).rows[0].content
        run = await kernel.exec("/bin/jq", ["-n", "1"], authority=ANN)
        print(label, "| entries", listed, "|", repr(text.splitlines()[1][:40]), "| exec", run.exit_code, repr(run.stderr))
    print("== what wasiverse refuses with an exception")
    await refusals(fs)


if __name__ == "__main__":
    asyncio.run(main())
