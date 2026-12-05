"""Probe 08: what a vid does at a deleted path on today's tree, in a write, in a restore, and beside a trash path."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path as FsPath

sys.path.insert(0, str(FsPath(__file__).parent))

from harness import ALICE, SYSTEM, brief, make, show

from vfs.paths import Path, resolve_path
from vfs.preconditions import Site, required_by_mount

OTHER = "0" * 20


async def deleted_file(fs, path: str) -> tuple[str, str]:
    """A file written and deleted at *path*: the vid its delete reported, and the vid the trash view reports."""
    await fs.write(path=path, content="first\n", parents=True, authority=ALICE)
    gone = (await fs.delete(path, authority=ALICE)).observations[0]
    seen = (await fs.stat("/.vfs/trash" + path, authority=ALICE)).observations[0]
    return gone.vid, seen.vid


def refusal(result) -> str:
    """The data of a result's first error, with a value that changes from run to run left out."""
    data = result.errors[0].data or {}
    return ", ".join(key if key in {"vid", "vfs.deleted_at"} else f"{key}={data[key]}" for key in sorted(data))


async def main() -> None:
    fs, storage = make()

    print("== 1. a write at a deleted file's path that requires a vid")
    forms = (
        ("if_vid=<the trash view's vid>", "seen", {}),
        ("if_vid=<the vid the delete reported>", "gone", {}),
        ("if_vid=<the trash view's vid>, append=True", "seen", {"append": True}),
        ('if_vid="absent"', "absent", {}),
        ('if_vid="absent", append=True', "absent", {"append": True}),
    )
    for number, (label, which, extra) in enumerate(forms):
        path = f"/w/{number}.txt"
        gone, seen = await deleted_file(fs, path)
        vid = {"seen": seen, "gone": gone, "absent": "absent"}[which]
        result = show(label, await fs.write(path=path, content="second\n", if_vid=vid, authority=ALICE, **extra))
        if result.errors and result.errors[0].data:
            print(f"      data keys: {refusal(result)}")

    print("== 2. the vid a delete reports, the vid the trash view reports, and a restore that requires each")
    await fs.write(path="/r/seen.txt", content="first\n", parents=True, authority=ALICE)
    made = (await fs.stat("/r/seen.txt", authority=ALICE)).observations[0]
    gone = (await fs.delete("/r/seen.txt", authority=ALICE)).observations[0]
    seen = (await fs.stat("/.vfs/trash/r/seen.txt", authority=ALICE)).observations[0]
    print(f"  the live row: path={made.path} version={made.version}")
    print(f"  the delete's row: path={gone.path} version={gone.version} status={gone.status}")
    print(f"      its vid is the live row's: {gone.vid == made.vid}")
    print(f"  the trash view's row: path={seen.path} version={seen.version}")
    print(f"      its vid is the delete's: {seen.vid == gone.vid}")
    refused = await fs.restore("/r/seen.txt", if_vid=gone.vid, authority=ALICE)
    show("restore, if_vid=<the vid the delete reported>", refused)
    data = refused.errors[0].data
    print(f"      data: version={data['version']}, vid is the trash view's: {data['vid'] == seen.vid}")
    show("restore, if_vid=<another vid>", await fs.restore("/r/seen.txt", if_vid=OTHER, authority=ALICE))
    show("restore, if_vid=<the trash view's vid>", await fs.restore("/r/seen.txt", if_vid=seen.vid, authority=ALICE))
    await deleted_file(fs, "/r/mark.txt")
    show('restore, if_vid="absent"', await fs.restore("/r/mark.txt", if_vid="absent", authority=ALICE))

    print("== 3. a trash path beside a vid: the kernel's resolve, a key of if_vids, and the storage's lookup of a key")
    _, seen_vid = await deleted_file(fs, "/t/f.txt")
    trash_path = "/.vfs/trash/t/f.txt"
    print(f"  resolve_path({trash_path!r}, mutation=True): {resolve_path(trash_path, mutation=True).error!r}")
    show("restore of the trash path", await fs.restore(trash_path, authority=ALICE))
    guarded = await fs.restore(trash_path, if_vid=seen_vid, authority=ALICE)
    show("restore of the trash path, if_vid=<the trash view's vid>", guarded)
    full = resolve_path(trash_path).path
    keyed = required_by_mount({trash_path: seen_vid}, {full: Site(Path("/"), full)}, noun="the path")
    print(f"  required_by_mount, a key that is the trash path of its target: {keyed.kind.value} {keyed.message!r}")
    try:
        print(f"  _is_the_roots_trash({trash_path!r}): {fs._is_the_roots_trash(trash_path)}")
    except AssertionError as failure:
        print(f"  _is_the_roots_trash({trash_path!r}): AssertionError {str(failure)!r}")
    handed = (await fs.stat(trash_path, authority=ALICE)).observations
    print(f"  the row the trash view hands back reports path={handed[0].path}")
    by_path = await fs.restore(observations=handed, if_vids={handed[0].path: OTHER}, authority=ALICE)
    show("restore(observations=[that row], if_vids={its path: another vid})", by_path)
    by_trash_path = await fs.restore(observations=handed, if_vids={trash_path: OTHER}, authority=ALICE)
    show("restore(observations=[that row], if_vids={its trash path: another vid})", by_trash_path)
    twice = await fs.restore(observations=[handed[0], handed[0]], authority=ALICE)
    show("restore(observations=[that row, that row])", twice)
    unmatched = await storage.restore(path=Path("/t/f.txt"), if_vids={Path(trash_path): OTHER}, authority=SYSTEM)
    print(f"  the storage's restore of /t/f.txt, if_vids={{its trash path: another vid}}: {brief(unmatched)}")

    print("== 4. a write over a deleted directory, with the mark and plain")
    await fs.mkdir("/gone", authority=ALICE)
    await fs.delete("/gone", authority=ALICE)
    show('write, if_vid="absent"', await fs.write(path="/gone", content="x\n", if_vid="absent", authority=ALICE))
    show("write, plain", await fs.write(path="/gone", content="x\n", authority=ALICE))
    await fs.close()


asyncio.run(main())
