"""Differential: glob/grep path sets for awkward grant shapes. Usage: diff_vis.py <url> <out.json> <fillers>."""

import asyncio
import json
import sys

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

import os

if os.environ.get("DISABLE_PR137"):
    from vfs.storage.backends.database import reads as _reads
    from vfs.storage.backends.database import rights as _rights

    _rights.Visibility.row_predicate = lambda self, *, include_directories=False: None
    _reads._direct_child_parent = lambda glob, *, fold, trashed: None

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
ANON = Authority.anonymous()

LONG = "/long/" + "/".join(["d" * 60] * 15) + "/f.md"  # about 925 bytes

FILES = [
    "/a/b/x.md", "/a/b/sub/y.md", "/a/bc/y.md", "/a/b0/z.md", "/a/b-/w.md", "/a/b./v.md", "/a/top.md",
    "/pct%/f.md", "/pctX/f.md", "/und_/f.md", "/undX/f.md", "/brk[x]/f.md", "/brkx/f.md",
    "/back\\slash/f.md", "/quo'te/f.md", '/quo"te2/f.md', "/uni/é.md", "/uni/日本/f.md", "/unj/f.md",
    "/deep/1/2/3/4/5/6/7/8/9/10/11/12/f.md", "/deep/1/2/x.md", "/files/top.md", "/files/other.md",
    "/g/open.md", "/g/sub/secret/f.md", "/g/sub/secret/ok/f.md", "/g/sub/pub.md",
    "/nest/l1/f.md", "/nest/l1/l2/f.md", "/nest/l1/l2/l3/f.md", "/nest/other.md",
    "/v1/f.md", "/v10/f.md", "/v1-/f.md",
    "/del/keep.md", "/del/gone.md", "/root.md", LONG,
]
GRANTS = [
    ("/a/b", "read"), ("/files/top.md", "read"), ("/pct%", "read"), ("/und_", "read"), ("/brk[x]", "read"),
    ("/back\\slash", "read"), ("/quo'te", "read"), ("/uni", "read"), ("/deep/1/2/3", "read"),
    ("/nest", "list"), ("/nest/l1/l2", "read"), ("/v1", "read"), ("/del", "read"), ("/long", "read"),
    ("/g", "read"),
]
PATTERNS = [
    "/a/*", "/a/b*", "/a/b/*", "/a/b?", "/*", "/*/*", "**/*.md", "*.md", "/pct%/*", "/und_/*", "/brk[[]x]/*",
    "/back\\slash/*", "/quo'te/*", "/uni/*", "/uni/日本/*", "/deep/1/2/3/*", "/deep/**", "/files/*",
    "/files/top.md", "/a/b", "/a", "/g/*", "/g/sub/*", "/g/sub/secret/*", "/nest/*", "/nest/l1/*",
    "/nest/l1/l2/*", "/v1*", "/v1/*", "/del/*", "/long/*", LONG.rsplit("/", 1)[0] + "/*", "/a/b/sub", "/x/*",
    "/a/{b,bc}/*", "/a/b/*.md", "/?/*", "/a/b/s*",
]


def paths(result):
    if not result.success:
        return ["ERR " + ",".join(sorted(str(e.kind) for e in result.errors))]
    return sorted(str(r.path) for r in result.rows)


async def main(url: str, out: str, fillers: int) -> None:
    s = DatabaseStorage(url=url)
    found = {}
    try:
        filler_files = [f"/fill/f{n:05}/a.md" for n in range(fillers)]
        entries = [Entry(path=Path(p), content=f"lantern {p}\n") for p in FILES + filler_files]
        r = await s.write(entries=entries, parents=True, authority=SYSTEM)
        assert r.success, r.errors
        assert (await s.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        # Posture inside a granted subtree; rows labelled differently.
        assert (await s.set_posture(path=Path("/g/sub"), posture="read", authority=SYSTEM)).success
        assert (await s.set_posture(path=Path("/g/sub/secret"), posture="none", authority=SYSTEM)).success
        for p, lvl in GRANTS:
            g = await s.grant(path=Path(p), principal="bob", level=lvl, authority=SYSTEM)
            assert g.success, (p, g.errors)
        for n in range(fillers):
            assert (await s.grant(path=Path(f"/fill/f{n:05}"), principal="bob", level="read", authority=SYSTEM)).success
        # bob owns a row whose grant is then revoked: visible only through the owner floor.
        assert (await s.grant(path=Path("/bobw"), principal="bob", level="read_write", authority=SYSTEM)).success
        w = await s.write(entries=[Entry(path=Path("/bobw/own.md"), content="lantern own\n")], parents=True, authority=BOB)
        assert w.success, w.errors
        assert (await s.revoke(path=Path("/bobw"), principal="bob", authority=SYSTEM)).success
        assert (await s.delete(path=Path("/del/gone.md"), authority=SYSTEM)).success
        for gp in ("/a/b/sub/y.md", "/g/sub/secret/f.md", "/a/bc/y.md", "/a/b", "/nest/l1/f.md"):
            assert (await s.delete(path=Path(gp), authority=SYSTEM)).success, gp
        assert (await s.rebuild()).success
        dirty = [Entry(path=Path(p), content="lantern dirty\n") for p in ("/a/b/dirty.md", "/a/bc/dirty.md", "/g/sub/secret/d.md", "/fill/f00000/d.md" if fillers else "/x/d.md")]
        assert (await s.write(entries=dirty, parents=True, authority=SYSTEM)).success
        for who_name, who in (("bob", BOB), ("carol", Authority.of(Principal("carol")))):
            for pat in PATTERNS:
                for kind in (None, "file", "directory"):
                    res = await s.glob(patterns=(pat,), kind=kind, authority=who)
                    found[f"{who_name} glob {pat} kind={kind}"] = paths(res)
                # paginated
                acc, after = [], None
                for _ in range(500):
                    res = await s.glob(patterns=(pat,), after=after, limit=3, authority=who)
                    page = [str(r.path) for r in res.rows]
                    if not res.success:
                        acc.append("ERR")
                        break
                    acc += page
                    if len(page) < 3:
                        break
                    after = Path(page[-1])
                found[f"{who_name} glob-paged {pat}"] = acc
            from vfs.paths import TRASH_ROOT
            for tp in (TRASH_ROOT + "/**", TRASH_ROOT + "/*", TRASH_ROOT + "/del/*", TRASH_ROOT + "/a/b/*", TRASH_ROOT + "/g/sub/secret/*"):
                for kind in (None, "file", "directory"):
                    found[f"{who_name} trashglob {tp} {kind}"] = paths(await s.glob(patterns=(tp,), kind=kind, authority=who))
            for globs in ((), ("/a/b/*",), ("/a/*/*.md",), ("**/*.md",), ("/g/**",)):
                res = await s.grep(pattern="lantern", output_mode="files", globs=globs, authority=who)
                found[f"{who_name} grep {globs}"] = paths(res)
    finally:
        await s.close()
    with open(out, "w") as fh:
        json.dump(found, fh, indent=0, sort_keys=True)
    print("queries", len(found), "rows", sum(len(v) for v in found.values()))


asyncio.run(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
