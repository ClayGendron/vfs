"""What each face of /bin answers today on this branch: for a host's tool, which a wasiverse word's row copies, and for a wasiverse word.

A host's tool `hello` stands in for a served word: part 6 gives a word a tool's row, and part 9's lookup
reads only that row. Rights questions are counted by wrapping `vfs.catalogue.ask_rungs`. Run in the vfs
project environment, which has no wasiverse:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It prints what each call answers and counts; it times nothing.
"""

import asyncio

import vfs.catalogue as catalogue_module
from vfs import AsyncVirtualFileSystem, Authority, Decision, ExecStep, Principal, ReadStep, StatStep, policy, tool

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
asked: list[int] = []
_real_ask = catalogue_module.ask_rungs


async def counting_ask(storage, mount_path, caps, seams, who):
    asked.append(len(seams))
    return await _real_ask(storage, mount_path, caps, seams, who)


catalogue_module.ask_rungs = counting_ask


@policy
async def deny_alice_hello_read(step: ReadStep) -> Decision:
    if "alice" in str(step.authority.actor) and str(step.path) == "/bin/hello":
        return Decision.deny("alice may not read hello's manual")
    return Decision.allow()


@policy
async def deny_bob_hello_exec(step: ExecStep) -> Decision:
    if "bob" in str(step.authority.actor) and str(step.path) == "/bin/hello":
        return Decision.deny("bob may not run hello")
    return Decision.allow()


@policy
async def deny_carol_hello_stat(step: StatStep) -> Decision:
    if "carol" in str(step.authority.actor) and str(step.path) == "/bin/hello":
        return Decision.deny("carol may not stat hello")
    return Decision.allow()


@tool
def hello(name: str) -> str:
    """Say hello to a name.

    A host's tool standing in for a served word.
    """
    return f"hello {name}"


def kinds(answer) -> list[str]:
    return [e.kind.value for e in answer.errors]


async def main() -> None:
    fs = AsyncVirtualFileSystem(policies=[deny_alice_hello_read, deny_bob_hello_exec, deny_carol_hello_stat])
    system = Authority.system()
    await fs.grant("/", "alice", "read_write", authority=system)
    await fs.grant("/", "bob", "read_write", authority=system)

    print("A. no tool of a host: ls /bin as alice")
    asked.clear()
    rows = await fs.ls("/bin", authority=ALICE)
    print("   rows", [str(r.path) for r in rows.rows], "errors", kinds(rows), "rights questions", asked)
    for verb in ("stat", "read"):
        answer = await getattr(fs, verb)("/bin/jq", authority=ALICE)
        print(f"   {verb} /bin/jq:", kinds(answer), len(answer.rows))
    g = await fs.glob("*", paths=["/bin"], authority=ALICE)
    print("   glob * in /bin:", [str(r.path) for r in g.rows], kinds(g))

    fs.add_tool(hello)
    print("B. one host tool `hello`, alice and bob each hold read_write at /")
    asked.clear()
    rows = await fs.ls("/bin", authority=BOB)
    print("   ls /bin as bob:", [str(r.path) for r in rows.rows], "rights questions (seams each)", asked)
    st = await fs.stat("/bin/hello", authority=BOB)
    print("   stat row fields:", sorted(st.rows[0].populated), "size", st.rows[0].size_bytes, "exec", st.rows[0].executable)
    rd = await fs.read("/bin/hello", authority=BOB)
    print("   read /bin/hello as bob:", repr(rd.rows[0].content[:40]), "size", rd.rows[0].size_bytes)
    rr = await fs.read("/bin/hello", range=(0, 5), authority=BOB)
    print("   read range (0,5):", repr(rr.rows[0].content))
    rv = await fs.read("/bin/hello", version=1, authority=BOB)
    print("   read version=1:", kinds(rv))

    print("C. the shell's faces, as bob (exec of hello denied to bob by a policy)")
    for line in ("which hello", "type hello", "type -t hello", "type -a hello", "type -P hello", "command -v hello",
                 "hello --help | head -1", "man hello | head -1", "help hello | head -1", "cat /bin/hello | head -1",
                 "ls /bin", "grep -l name /bin/*"):
        run = await fs.cli(line, authority=BOB)
        print(f"   {line!r} -> {run.exit_code} out={run.stdout.strip()[:60]!r} err={run.stderr.strip()[:80]!r}")
    run = await fs.exec("/bin/hello", ["--help"], authority=BOB)
    print("   exec /bin/hello --help as bob:", run.exit_code, kinds(run))

    print("D. as alice (read of hello's manual denied to alice by a policy)")
    rd = await fs.read("/bin/hello", authority=ALICE)
    print("   read /bin/hello:", kinds(rd))
    gr = await fs.grep("name", paths=["/bin"], authority=ALICE)
    print("   grep name in /bin:", [str(h.path) for h in gr.rows], kinds(gr))
    run = await fs.exec("/bin/hello", ["--help"], authority=ALICE)
    print("   exec /bin/hello --help:", run.exit_code, kinds(run), repr(run.stdout[:24]))
    for line in ("which hello", "hello --help | head -1"):
        run = await fs.cli(line, authority=ALICE)
        print(f"   {line!r} -> {run.exit_code} out={run.stdout.strip()[:60]!r}")
    run = await fs.cli("echo x | hello --help | head -1", authority=ALICE)
    print("   'echo x | hello --help' ->", run.exit_code, repr(run.stdout.strip()[:40]), repr(run.stderr.strip()[:80]))
    run = await fs.exec("/bin/hello", ["--help"], stdin=b"x", authority=ALICE)
    print("   exec --help with stdin:", run.exit_code, kinds(run), repr(run.stderr.strip()[:80]))
    print("   exec_takes_input(['--help']):", await fs.exec_takes_input("/bin/hello", ["--help"], authority=ALICE))
    print("E. scoped search over /bin as bob:", end=" ")
    s = await fs.search("say hello", paths=["/bin"], authority=BOB)
    print(len(s.rows), "hits", kinds(s))
    print("F. a name nothing serves, and a PATH without /bin, as bob")
    for line in ("which python3", "type python3", "type -P python3", "PATH=/usr/bin; which hello", "type -t sed"):
        run = await fs.cli(line, authority=BOB)
        print(f"   {line!r} -> {run.exit_code} out={run.stdout.strip()[:60]!r} err={run.stderr.strip()[:60]!r}")
    print("G. carol, denied the stat step at /bin/hello by a policy")
    carol = Authority.of(Principal("carol"))
    await fs.grant("/", "carol", "read_write", authority=system)
    for line in ("hello x", "which hello", "cat /bin/hello | head -1"):
        run = await fs.cli(line, authority=carol)
        print(f"   {line!r} -> {run.exit_code} out={run.stdout.strip()[:40]!r} err={run.stderr.strip()[:60]!r}")
    st = await fs.stat("/bin/hello", authority=carol)
    print("   the stat verb:", kinds(st))
    await fs.close()


asyncio.run(main())
