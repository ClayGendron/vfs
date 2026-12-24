"""What closing one word of a program leaves open, and what a run meets in its input, folders, home and root.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

It uses the provider and the one replaced function of `what_a_word_is_handed_and_what_exec_answers`, beside it. It
serves `utils` in the first part alone, to show why the word is withheld. It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio

import vfs.catalogue
import what_a_word_is_handed_and_what_exec_answers as words
from vfs import AsyncVirtualFileSystem, Authority, Decision, policy
from vfs.steps import ExecStep
from what_a_word_is_handed_and_what_exec_answers import ANN, BOB, PROGRAMS, REFUSED, WORDS, show, with_programs

SYSTEM, NOBODY = Authority.system(), Authority.anonymous()


def served(names: tuple[str, ...] = WORDS, **options: object) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(**options)
    fs._catalogue = with_programs(fs._catalogue, names)
    return fs


async def put(fs: AsyncVirtualFileSystem, files: dict[str, str], who: Authority = SYSTEM) -> None:
    for path, body in files.items():
        made = await fs.write(path=path, content=body, parents=True, authority=who)
        if not made.success:
            print("not written:", path, [e.message for e in made.errors])


@policy
async def no_sha256sum(step: ExecStep) -> Decision:
    """Deny the entry /bin/sha256sum."""
    return Decision.deny("no sums") if str(step.path) == "/bin/sha256sum" else Decision.allow()


async def closed() -> None:
    print("== a closed word, with the word `utils` served")
    fs = served(tuple(PROGRAMS))
    await put(fs, {"/w/a.txt": "abc\n"})
    for name in ("rev", "rg", "jq"):
        print("posture none at", name, (await fs.set_posture(f"/bin/{name}", "none", authority=SYSTEM)).success)
    fs.add_policy(no_sha256sum)
    for line in ("rev /w/a.txt", "utils rev /w/a.txt", "sha256sum /w/a.txt", "utils sha256sum /w/a.txt"):
        await show(fs, line)
    print("== the same with `utils` withheld")
    fs = served()
    await put(fs, {"/w/a.txt": "abc\n"})
    print("before any call, posture none at rev:", (await fs.set_posture("/bin/rev", "none", authority=SYSTEM)).success)
    await show(fs, "rev /w/a.txt; utils rev /w/a.txt")
    for name, line in {"rg": "rg -l abc /w; ripgrep -l abc /w", "jq": "jq -n 1; jaq -n 1"}.items():
        await fs.set_posture(f"/bin/{name}", "none", authority=SYSTEM)
        await show(fs, line)
    for name in ("ripgrep", "jaq"):
        await fs.set_posture(f"/bin/{name}", "none", authority=SYSTEM)
    await show(fs, "rg -l abc /w; ripgrep -l abc /w; jq -n 1; jaq -n 1")


async def met() -> None:
    fs = served()
    await put(
        fs,
        {
            "/w/log": "zzz\n",
            "/w/M.pm": "package M; sub go { 'from M' } 1;",
            "/w/s.pl": "use FindBin; use lib $FindBin::Bin; use M; print M::go(), qq(\\n);",
            "/w/h.jq": 'def go: "from h";',
            "/w/m.jq": 'import "h" as h {search:"./"}; h::go',
            "/d:1/x": "abc\n",
            "/back\\s/x": "abc\n",
            "/end./x": "abc\n",
            "/aux/x": "abc\n",
        },
    )
    print("== rg and a pipe")
    for line in ("cd /w; echo zzz-piped | rg zz", "cd /w; echo zzz-piped | rg zz -", "cd /w; echo zzz-piped | grep zz"):
        await show(fs, line)
    print("== a file beside the script")
    for line in ("cd /; perl /w/s.pl", "cd /; jq -n -f /w/m.jq"):
        await show(fs, line)
    print("== a working directory whose name wasiverse refuses")
    for folder in ("/d:1", "/back\\s", "/end.", "/aux"):
        run = await fs.exec("/bin/rev", ["x"], cwd=folder, authority=ANN)
        shell = await fs.exec("/bin/cat", ["x"], cwd=folder, authority=ANN)
        print(folder, "rev", run.exit_code, run.success, repr(run.stderr), "| cat", shell.exit_code)
    print("== HOME of a caller with no home")
    await put(fs, {"/.jq/h.jq": 'def go: "from /.jq";'}, BOB)
    await show(fs, "cd /; jq -n 'import \"h\" as h; h::go'", NOBODY)
    await show(fs, "cd /; jq -n 'import \"h\" as h; h::go'", ANN)
    print("== the reads and listings refused in a run whose caller did nothing wrong")
    for who, name in ((ANN, "ann"), (NOBODY, "no name")):
        for word in WORDS:
            REFUSED.clear()
            given = {"rg": ["zz", "/w"], "ripgrep": ["zz", "/w"], "sqlite3": ["/w/t.db", "create table if not exists t(a)"]}
            args = given.get(word, ["/w/log"]) if word not in ("awk", "jq", "jaq", "perl") else ["-h"]
            if word != "yes":
                await fs.exec(f"/bin/{word}", args, cwd="/w", stdin=b"", authority=who)
            if REFUSED:
                print(name, word, sorted(set(REFUSED)))
    print("== what exec's own gate refuses")
    for label, given in {
        "a word with a NUL": {"args": ["a\0b"]},
        "a value with a NUL": {"env": {"A": "a\0b"}},
        "an empty name": {"env": {"": "1"}},
        "a name with =": {"env": {"A=B": "1"}},
        "a name with a NUL": {"env": {"A\0": "1"}},
    }.items():
        words.CALLS.clear()
        run = await fs.exec("/bin/rev", authority=ANN, **given)
        print(label, run.exit_code, [str(e.kind) for e in run.errors], "runs begun:", len(words.CALLS))


async def roots() -> None:
    print("== a root the system may not write, or that masks exec")
    for options in ({"permissions": "read"}, {"deny_ops": ("write",)}, {"deny_ops": ("exec",)}):
        fs = served(**options)
        print(options, "entries of /bin:", len((await fs.ls("/bin", authority=ANN)).rows))
        await show(fs, "echo abc | tr a b; echo abc | rev")


async def turns() -> None:
    print("== one line at a time, and a line behind one that runs a program")
    fs = served(shell_budgets={"lines": 1})
    await put(fs, {"/w/a.txt": "abc\n"})
    ended: list[str] = []

    async def noted(label: str, call: object) -> None:
        await call
        ended.append(label)

    words.CALLS.clear()
    first = asyncio.create_task(noted("the program's line", fs.cli("awk 'BEGIN { while (i++ < 3e8); }'", authority=ANN)))
    while not words.CALLS and not first.done():
        await asyncio.sleep(0.01)
    line = noted("another caller's line of cat", fs.cli("cat /w/a.txt", authority=BOB))
    await asyncio.gather(first, line, noted("another caller's read", fs.read("/w/a.txt", authority=BOB)))
    print("ended in this order:", ended)


async def main() -> None:
    vfs.catalogue._exec_shipped = words.exec_shipped
    for part in (closed, met, roots, turns):
        await part()


asyncio.run(main())
