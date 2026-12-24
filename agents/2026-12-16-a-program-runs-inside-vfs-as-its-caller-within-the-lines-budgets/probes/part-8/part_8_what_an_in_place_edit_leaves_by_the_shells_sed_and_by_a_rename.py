"""What an in-place edit leaves in vfs today, by the shell's own `sed -i` and by the verbs part 4 maps
wasiverse's `sed -i` to: a new file `.!42!a.txt` written beside it, then `move(replace=True)` over it,
each guarded by the version the run read (part 4 decisions 9 to 11, 16 and 17). Also what the shell
answers for `sed` today: `which`, `type`, `--help`, `--version`, and `add_tool` of a tool named `sed`, and which of the 31 words any table of the shell holds.

Run in the vfs project environment, which has no wasiverse:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

`bob` writes `/work/a.txt` with the executable bit and keeps two versions; `alice`, granted read_write at
`/`, edits it. It prints what each call answers and counts rows; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
from vfs.shell.host import library_programs
from vfs.tools import _shell_clash

WORDS = (
    "python python3 js node bun qjs perl jq jaq awk comm paste readlink realpath ln du df yes "
    "md5sum sha256sum base64 diff cmp rev column less sqlite3 rg ripgrep sed utils"
).split()

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
COLS = frozenset({"path", "owner_id", "executable", "version", "size_bytes"})


async def setup() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/work", authority=SYSTEM)
    for who in ("alice", "bob"):
        await fs.grant("/", who, "read_write", authority=SYSTEM)
    await fs.write(path="/work/a.txt", content="a TODO\n", executable=True, authority=BOB)
    await fs.write(path="/work/a.txt", content="a TODO\nb\n", authority=BOB)
    return fs


async def show(fs: AsyncVirtualFileSystem, label: str) -> None:
    st = await fs.stat("/work/a.txt", columns=COLS, authority=ALICE)
    vs = await fs.versions("/work/a.txt", authority=ALICE)
    trash = await fs.ls("/trash", authority=ALICE)
    work = await fs.ls("/work", authority=ALICE)
    row = st.rows[0] if st.rows else None
    print(f"   {label}: owner {getattr(row, 'owner_id', None)!r} executable {getattr(row, 'executable', None)!r} "
          f"versions {len(vs.rows)}; /work {[r.path for r in work.rows]}; /trash {[r.path for r in trash.rows]}")
    body = await fs.read("/work/a.txt", authority=ALICE)
    print(f"   body {body.rows[0].content!r}" if body.rows else f"   read {[e.kind for e in body.errors]}")


async def main() -> None:
    fs = await setup()
    print("A. the shell's sed -i, as alice")
    await show(fs, "before")
    run = await fs.cli("cd /work; sed -i s/TODO/FIXME/ a.txt; echo st=$?", authority=ALICE)
    print("   line:", run.exit_code, repr(run.stdout), repr(run.stderr))
    await show(fs, "after")

    fs = await setup()
    print("B. the verbs part 4 maps wasiverse's sed -i to, as alice")
    tmp = "/work/.!42!a.txt"
    st = await fs.stat("/work/a.txt", columns=frozenset({"kind", "version", "vid"}), authority=ALICE)
    seen = st.rows[0].vid
    gone = await fs.stat(tmp, authority=ALICE)
    print("   unlink's stat of the temporary:", [e.kind for e in gone.errors])
    body = await fs.read("/work/a.txt", authority=ALICE)
    made = await fs.write(path=tmp, content=body.rows[0].content.replace("TODO", "FIXME"), if_absent=True, authority=ALICE)
    print("   write of the temporary:", made.success, [e.kind for e in made.errors])
    tmp_vid = (await fs.stat(tmp, columns=frozenset({"version", "vid"}), authority=ALICE)).rows[0].vid
    moved = await fs.move(tmp, "/work/a.txt", replace=True, if_vid=tmp_vid, if_dest_vid=seen, authority=ALICE)
    print("   move over a.txt:", moved.success, [(e.kind, str(e)[:200]) for e in moved.errors])
    await show(fs, "after")

    fs = await setup()
    print("C. the same rename when bob changed a.txt after alice read it")
    st = await fs.stat("/work/a.txt", columns=frozenset({"version", "vid"}), authority=ALICE)
    seen = st.rows[0].vid
    await fs.write(path=tmp, content="mine\n", if_absent=True, authority=ALICE)
    await fs.write(path="/work/a.txt", content="bob's change\n", authority=BOB)
    tmp_vid = (await fs.stat(tmp, columns=frozenset({"version", "vid"}), authority=ALICE)).rows[0].vid
    moved = await fs.move(tmp, "/work/a.txt", replace=True, if_vid=tmp_vid, if_dest_vid=seen, authority=ALICE)
    print("   move over a.txt:", moved.success, [(e.kind, str(e)[:200]) for e in moved.errors])
    await show(fs, "after")

    fs = await setup()
    print("D. what the shell answers for sed today")
    for line in ("type -t sed", "which sed; echo st=$?", "sed --version | head -1", "sed --help | head -2",
                 "printf 'x\\n' | sed s/x/y/", "man sed | head -1"):
        run = await fs.cli(line, authority=ALICE)
        print(f"   {line!r} -> {run.exit_code} {run.stdout!r} {run.stderr.strip()[:120]!r}")
    st = await fs.stat("/bin/sed", authority=ALICE)
    print("   stat /bin/sed:", [e.kind for e in st.errors], len(st.rows))

    @tool
    def sed(text: str) -> str:
        """A host's tool named as the shell's sed."""
        return text

    try:
        fs.add_tool(sed)
        print("   add_tool named sed: taken")
    except ValueError as exc:
        print("   add_tool named sed:", exc)


    print("E. of the 31 words, those a table of the shell holds:",
          {w: _shell_clash(w) for w in WORDS if _shell_clash(w)}, "of", len(WORDS),
          "; library programs:", len(library_programs()))


asyncio.run(main())
