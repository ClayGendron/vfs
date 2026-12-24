"""Whether the amended door `read` (part 13 decision 9) ever hands a program a cut body with the file's vid.

A prototype of decision 9 as amended: the door always sends `range=(start, length)`, `length` defaulting
to `DOOR_BODY_BYTES` and refused above it, under `verb_ceilings(read_bytes=DOOR_BODY_BYTES)`; then, on the
payload, a row whose body does not run from 0 to `size_bytes` is removed with a `truncated` error at its
path when the program named no `length`, and loses its `vid` when it did. Each case then tries the
outcome's pattern, `write(path, content=row["content"] + "done\\n", if_vid=row["vid"])`.

Asks: A. a 6 MB file read alone and written back; B. a 20 MB file read with no length; C. a 20 MB file read
with a length of 1 MiB; D. ten files of 1 MiB read at once, what is dropped and what tells the program;
E. the unamended verb call the review's probe made, for contrast.

Run from the repository root:

    timeout 300 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13/part_13_whether_the_amended_door_read_ever_hands_a_cut_body_with_its_vid.py

It counts bytes; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority
from vfs.deadline import verb_ceilings

SYSTEM = Authority.system()
DOOR_BODY_BYTES = 8 << 20


class Refused(Exception):
    pass


async def door_read(fs, paths, start=0, length=None):
    if length is not None and length > DOOR_BODY_BYTES:
        raise Refused(f"read: ask for at most {DOOR_BODY_BYTES} bytes a call")
    with verb_ceilings(read_bytes=DOOR_BODY_BYTES):
        res = await fs.read(paths=paths, range=(start, length or DOOR_BODY_BYTES), authority=SYSTEM)
    payload = res.to_payload(include_bytes=False, max_errors=150)
    rows, errors = [], list(payload["errors"])
    for row in payload["rows"]:
        whole = row.get("range_start", 0) == 0 and row.get("range_length", 0) >= (row.get("size_bytes") or 0)
        if whole:
            rows.append(row)
        elif length is None:
            errors.append({"kind": "vfs.budget_exhausted.truncated", "path": row["path"], "message": f"read: {row['path']} is {row['size_bytes']} bytes; read it with start and length"})
        else:
            rows.append({k: v for k, v in row.items() if k != "vid"})
    payload["rows"], payload["errors"] = rows, errors
    return payload


async def write_back(fs, path, payload):
    row = next((r for r in payload["rows"] if r["path"] == path), None)
    if row is None:
        return "no row to write back"
    try:
        vid = row["vid"]
    except KeyError:
        return "row['vid'] raised KeyError; nothing written"
    w = await fs.write(path=path, content=row["content"] + "done\n", if_vid=vid, authority=SYSTEM)
    after = await fs.stat(path, authority=SYSTEM)
    return f"guarded write success={w.success}; size after={after.rows[0].size_bytes}"


async def main():
    fs = AsyncVirtualFileSystem()
    line = "x" * 999 + "\n"
    await fs.write(path="/w/six.txt", content=line * 6_000, parents=True, authority=SYSTEM)
    await fs.write(path="/w/twenty.txt", content=line * 20_000, authority=SYSTEM)
    for i in range(10):
        await fs.write(path=f"/w/m{i}.txt", content=line * 1_049, authority=SYSTEM)

    print("== A. 6 MB file, no length")
    p = await door_read(fs, ["/w/six.txt"])
    r = p["rows"][0]
    print(f"rows={len(p['rows'])} errors={[e['kind'] for e in p['errors']]} size={r['size_bytes']} range=({r['range_start']},{r['range_length']}) has vid={'vid' in r}")
    print("  ", await write_back(fs, "/w/six.txt", p))

    print("== B. 20 MB file, no length")
    p = await door_read(fs, ["/w/twenty.txt"])
    print(f"rows={len(p['rows'])} errors={[(e['kind'], e['message']) for e in p['errors']]}")
    print("  ", await write_back(fs, "/w/twenty.txt", p))

    print("== C. 20 MB file, length 1 MiB")
    p = await door_read(fs, ["/w/twenty.txt"], length=1 << 20)
    r = p["rows"][0]
    print(f"rows={len(p['rows'])} errors={p['errors']} size={r['size_bytes']} range=({r['range_start']},{r['range_length']}) has vid={'vid' in r} keys={sorted(r)}")
    print("  ", await write_back(fs, "/w/twenty.txt", p))
    try:
        await door_read(fs, ["/w/twenty.txt"], length=(8 << 20) + 1)
    except Refused as exc:
        print("   a length over DOOR_BODY_BYTES:", exc)

    print("== D. ten files of 1,049,000 bytes, no length")
    paths = [f"/w/m{i}.txt" for i in range(10)]
    p = await door_read(fs, paths)
    got = [r["path"] for r in p["rows"]]
    print(f"rows={len(got)} every row whole with vid={all('vid' in r and r['range_length'] == r['size_bytes'] for r in p['rows'])}")
    print(f"   paths without a row={[x for x in paths if x not in got]}")
    print(f"   errors={[(e['kind'], e['message'][:110], e.get('data')) for e in p['errors']]}")

    print("== E. the unamended call: range=(0, 838860) of ten paths, the 20 MB file among them")
    res = await fs.read(paths=["/w/twenty.txt"] + paths[:9], range=(0, 838_860), authority=SYSTEM)
    row = next(r for r in res.rows if r.path == "/w/twenty.txt")
    w = await fs.write(path="/w/twenty.txt", content=row.content + "done\n", if_vid=row.vid, authority=SYSTEM)
    after = await fs.stat("/w/twenty.txt", authority=SYSTEM)
    print(f"guarded write of the cut body success={w.success}; size after={after.rows[0].size_bytes} (was 20000000)")


asyncio.run(main())
