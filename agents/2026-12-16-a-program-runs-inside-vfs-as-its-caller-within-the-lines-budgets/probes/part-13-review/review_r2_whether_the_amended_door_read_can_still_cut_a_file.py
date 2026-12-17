"""Whether the amended door `read` (part 13 decision 9) can still hand a program a part with a vid, or let a write cut a file.

The same prototype of decision 9 as the writer's cut probe: always `range=(start, length or 8 MiB)` under
`verb_ceilings(read_bytes=8 MiB)`, then a row that does not run from 0 to `size_bytes` becomes a `truncated`
error with no `length` named, or loses its `vid` with one. Cases the writer's probe did not run:
A. a text file of exactly 8 MiB and one of 8 MiB plus one byte;
B. a text file of two-byte characters, whole (2 MB) and across the cut (10 MB, a named odd length);
C. a bytes body, small and over the bound, with default columns and with `columns={"content"}`;
D. a batch whose first path is over the bound;
E. a guarded write that takes its vid from `stat`, or from an earlier whole read, beside a named part;
F. an `edit` of a file over the bound under `edit_bytes`.

Run from the repository root:

    timeout 300 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13-review/review_r2_whether_the_amended_door_read_can_still_cut_a_file.py

It counts bytes; it times nothing.
"""

import asyncio
import os

from vfs import AsyncVirtualFileSystem, Authority
from vfs.deadline import verb_ceilings

SYSTEM = Authority.system()
B = 8 << 20


async def door_read(fs, paths, start=0, length=None, columns=None):
    with verb_ceilings(read_bytes=B):
        res = await fs.read(paths=paths, range=(start, length or B), columns=columns, authority=SYSTEM)
    payload = res.to_payload(include_bytes=False, max_errors=150)
    rows, errors = [], [(e["kind"], e.get("path")) for e in payload["errors"]]
    for row in payload["rows"]:
        whole = row.get("range_start", 0) == 0 and row.get("range_length", 0) >= (row.get("size_bytes") or 0)
        if whole:
            rows.append(row)
        elif length is None:
            errors.append(("door.truncated", row["path"]))
        else:
            rows.append({k: v for k, v in row.items() if k != "vid"})
    return rows, errors


def show(label, rows, errors):
    print(label)
    for r in rows:
        body = r.get("content")
        print(f"   {r['path']}: size={r.get('size_bytes')} range=({r.get('range_start')},{r.get('range_length')}) vid={'vid' in r} content_chars={None if body is None else len(body)} content_bytes={None if body is None else len(body.encode())} source={r.get('source')} keys_has_data={'data' in r}")
    print(f"   errors={errors}")


async def main():
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/w/eight.txt", content="a" * B, parents=True, authority=SYSTEM)
    await fs.write(path="/w/eight1.txt", content="a" * (B + 1), authority=SYSTEM)
    await fs.write(path="/w/e2.txt", content="é" * 1_000_000, authority=SYSTEM)
    await fs.write(path="/w/e10.txt", content="é" * 5_000_000, authority=SYSTEM)
    await fs.write(path="/w/small.bin", data=b"\xff\x00" + os.urandom(100_000), authority=SYSTEM)
    await fs.write(path="/w/big.bin", data=b"\xff\x00" + os.urandom(10_000_000), authority=SYSTEM)
    await fs.write(path="/w/one.txt", content="one\n", authority=SYSTEM)

    print("== A. exactly 8 MiB and 8 MiB + 1, no length")
    show("eight", *await door_read(fs, ["/w/eight.txt"]))
    show("eight+1", *await door_read(fs, ["/w/eight1.txt"]))

    print("== B. two-byte characters")
    show("2 MB whole", *await door_read(fs, ["/w/e2.txt"]))
    show("10 MB, no length", *await door_read(fs, ["/w/e10.txt"]))
    show("10 MB, length 1,000,001 (odd)", *await door_read(fs, ["/w/e10.txt"], length=1_000_001))
    show("10 MB, start 1 length 1,000 (mid-character)", *await door_read(fs, ["/w/e10.txt"], start=1, length=1_000))

    print("== C. bytes bodies")
    show("small.bin default columns", *await door_read(fs, ["/w/small.bin"]))
    show("small.bin columns content", *await door_read(fs, ["/w/small.bin"], columns=frozenset({"content", "size_bytes", "vid", "source"})))
    show("big.bin default columns", *await door_read(fs, ["/w/big.bin"]))

    print("== D. a batch whose first path is over the bound")
    show("[eight1, one]", *await door_read(fs, ["/w/eight1.txt", "/w/one.txt"]))
    show("[one, eight1]", *await door_read(fs, ["/w/one.txt", "/w/eight1.txt"]))

    print("== E. a vid from stat, or from an earlier whole read, beside a named part")
    vid = (await fs.stat("/w/e10.txt", authority=SYSTEM)).rows[0].vid
    rows, _ = await door_read(fs, ["/w/e10.txt"], length=1_000_000)
    w = await fs.write(path="/w/e10.txt", content=rows[0]["content"] + "done\n", if_vid=vid, authority=SYSTEM)
    after = (await fs.stat("/w/e10.txt", authority=SYSTEM)).rows[0].size_bytes
    print(f"   stat vid + named part: write success={w.success} size after={after} (was 10000000)")
    rows, _ = await door_read(fs, ["/w/e2.txt"])
    whole_vid = rows[0]["vid"]
    rows, _ = await door_read(fs, ["/w/e2.txt"], length=1_000)
    w = await fs.write(path="/w/e2.txt", content=rows[0]["content"], if_vid=whole_vid, authority=SYSTEM)
    after = (await fs.stat("/w/e2.txt", authority=SYSTEM)).rows[0].size_bytes
    print(f"   earlier whole read's vid + named part: write success={w.success} size after={after} (was 2000000)")

    print("== F. edit of a file over the bound")
    with verb_ceilings(edit_bytes=B):
        e = await fs.edit("/w/eight1.txt", old="aaaa", new="b", authority=SYSTEM)
    print(f"   edit eight+1 (no unique match expected): success={e.success} errors={[(x.kind.value, x.message[:80]) for x in e.errors]}")
    await fs.write(path="/w/eight1.txt", content="z" + "a" * B, authority=SYSTEM)
    with verb_ceilings(edit_bytes=B):
        e = await fs.edit("/w/eight1.txt", old="z", new="", authority=SYSTEM)
    after = (await fs.stat("/w/eight1.txt", authority=SYSTEM)).rows[0].size_bytes
    print(f"   edit that shrinks an 8 MiB + 1 file to 8 MiB: success={e.success} errors={[(x.kind.value, x.message[:80]) for x in e.errors]} size after={after}")


asyncio.run(main())
