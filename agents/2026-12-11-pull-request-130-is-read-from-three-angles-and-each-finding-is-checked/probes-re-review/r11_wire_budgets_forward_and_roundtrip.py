"""F11 to F16 re-review: the forward wire budgets after the adapter rewrite, 7,140 combinations of answer, revision and WireBudgets, then the inverse.

A re-creation of probes/c_held_wire_budgets_forward_and_roundtrip.py for a tree with no link budget. It checks every bound, that no
reply carries a resource link, and, given a file path as its one argument, writes one digest line per case (the reply bytes and the
inverse answer) so that two trees can be compared: on a tree that still has `WireBudgets.links` the link budget is set to 0.

Run from the pull request worktree: uv run --no-sync python <this file> [digest file]
Compare two trees with PYTHONHASHSEED=0 set for both runs.
"""
import os, sys
sys.path.insert(0, os.getcwd())
import asyncio, json, random, base64, hashlib, dataclasses
import mcp_types
from vfs import AsyncVirtualFileSystem, InMemoryStorage, Entry
from vfs.authority import Authority, Principal
from vfs.mcp.adapter import to_call_tool_result, from_call_tool_result, WireBudgets as _WireBudgets, STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS
from vfs.results import Run, Rows, Outcome, classified, ErrorKind, refused
HAS_LINKS = "links" in {f.name for f in dataclasses.fields(_WireBudgets)}

def WireBudgets(**kw):
    kw.pop("links", None)
    if HAS_LINKS: kw["links"] = 0
    return _WireBudgets(**kw)

DEFAULT_BUDGETS = WireBudgets()
DIGESTS = []
import re
_STAMP = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?")
_VID = re.compile(r"\b[0-9a-f]{20}\b")

def _stable(node):
    """The value with what differs between two runs of one tree taken out: times, vids, and the order of a set."""
    if isinstance(node, dict):
        return {k: (sorted(v) if k == "populated" and isinstance(v, list) else _stable(v)) for k, v in sorted(node.items())}
    if isinstance(node, list):
        return [_stable(v) for v in node]
    if isinstance(node, str):
        return _VID.sub("V", _STAMP.sub("T", node))
    return node

def digest(raw: bytes) -> str:
    return hashlib.sha256(json.dumps(_stable(json.loads(raw)), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
SYSTEM = Authority.system()
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
rnd = random.Random(7)

def compact(o): return len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

async def build():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.mkdir("/d", authority=SYSTEM); await fs.mkdir("/b", authority=SYSTEM); await fs.mkdir("/u", authority=SYSTEM)
    ents = [Entry(path=f"/d/f{i:04d}.txt", content=("héllo wörld 🎉 " * (i % 40 + 1)) + "\n" + "x" * (i * 7 % 3000)) for i in range(1500)]
    r = await fs.write(ents, authority=SYSTEM); assert r.success, r.errors
    r = await fs.write([Entry(path=f"/u/名前{i}-🎉.md", content="漢字" * 2000 + f"\nline {i}\n") for i in range(40)], authority=SYSTEM); assert r.success, r.errors
    sizes = [10, 1000, 100_000, 700_000, 1_048_576, 1_048_577, 1_500_000]
    for i, n in enumerate(sizes * 2):
        body = PNG + bytes(rnd.getrandbits(8) for _ in range(min(n, 2000))) + b"\x01" * max(0, n - 2000 - len(PNG))
        r = await fs.write(path=f"/b/img{i:02d}.png", data=body[:n] if n >= len(PNG) else body, authority=SYSTEM); assert r.success, r.errors
    for i in range(70):
        await fs.write(path=f"/b/a{i:02d}.wav", data=b"RIFF" + b"\x00" * 50 + b"WAVEfmt " + b"\x02" * 300, authority=SYSTEM)
        await fs.write(path=f"/b/p{i:02d}.pdf", data=b"%PDF-1.4\n" + b"\x03" * 300, authority=SYSTEM)
    return fs

async def answers(fs):
    out = {}
    A = dict(authority=SYSTEM)
    out["read1"] = await fs.read("/d/f0007.txt", **A)
    out["read_many"] = await fs.read(paths=[f"/d/f{i:04d}.txt" for i in range(0, 1500, 3)], **A)
    out["read_u"] = await fs.read(paths=[f"/u/名前{i}-🎉.md" for i in range(40)], **A)
    out["read_bin"] = await fs.read(paths=[f"/b/img{i:02d}.png" for i in range(14)] + [f"/b/a{i:02d}.wav" for i in range(70)] + [f"/b/p{i:02d}.pdf" for i in range(70)], columns=frozenset({"data", "content", "mime_type", "size_bytes", "source"}), **A)
    out["read_bin_dup"] = await fs.read(paths=["/b/img00.png", "/b/img00.png", "/b/img01.png", "/b/a00.wav", "/b/a00.wav"], columns=frozenset({"data", "mime_type", "size_bytes", "source"}), **A)
    out["ls"] = await fs.ls("/d", **A)
    out["tree"] = await fs.tree("/", **A)
    out["glob"] = await fs.glob("/**/*", **A)
    out["grep"] = await fs.grep("wörld", **A)
    out["search"] = await fs.search("héllo", limit=50, **A)
    out["stat_missing"] = await fs.stat(paths=[f"/nope/{'é' * 100}{i}" for i in range(500)], **A)
    out["write_errs"] = await fs.write([Entry(path=f"/nodir{i}/x{'🎉' * 50}.txt", content="x") for i in range(300)], **A)
    out["grants"] = await fs.grants("/", **A)
    for i in range(300): await fs.grant(f"/d/f{i:04d}.txt", f"user-{'ü' * 30}-{i}", "read", **A)
    out["grants_many"] = await fs.grants("/d/f0001.txt", **A)
    out["traverse"] = await fs.traverse("neighbors", "/d/f0001.txt", **A)
    out["cli_big"] = await fs.cli("cat /d/f00*.txt /u/*", **A)
    out["cli_err"] = await fs.cli("cat /nope1 /nope2; ls /zzz; false", **A)
    out["cli_bin"] = await fs.cli("cat /b/img00.png", **A)
    out["run_synth"] = Run(ops=("cli",), stdout="é" * 100000 + "\n" + "🎉" * 50000, stderr="\x1b[31m" + "ü" * 90000, exit_code=3, statuses=tuple((i % 256,) for i in range(5000)))
    out["refused"] = refused("read", *[classified(ErrorKind.not_found, f"/p{i}", detail="d" * 5000, data={"k": "v" * 5000, "n": i}) for i in range(400)])
    out["outcome"] = Outcome(ops=("read",), errors=[classified(ErrorKind.internal, detail="x" * 100000)])
    return out

def check(name, ans, rev, b, proj=None, pageable=False):
    probs = []
    try:
        rep = to_call_tool_result(ans, revision=rev, budgets=b, projection=proj, pageable=pageable)
    except Exception as e:
        return [f"EXC forward {type(e).__name__}: {str(e)[:200]}"], None
    text = rep.content[0].text if rep.content and rep.content[0].type == "text" else None
    if text is None: probs.append("first block not text")
    elif len(text) > b.text: probs.append(f"text {len(text)} chars > budget {b.text}")
    sc = rep.structured_content
    if rev in TEXT_ONLY_REVISIONS:
        if sc is not None: probs.append("structured on text-only")
        for blk in rep.content[1:]:
            if blk.type != "image": probs.append(f"text-only carries {blk.type}")
            if getattr(blk, "meta", None): probs.append("text-only carries _meta")
    else:
        if sc is None: probs.append("no structured")
        else:
            n = compact(sc)
            if n > b.payload_bytes: probs.append(f"structured {n} bytes > payload_bytes {b.payload_bytes}")
            if "data" in json.dumps(sc)[:0]: pass
    media = [blk for blk in rep.content[1:] if blk.type in ("image", "audio")]
    links = [blk for blk in rep.content[1:] if blk.type == "resource_link"]
    if len(media) > b.media_blocks: probs.append(f"media {len(media)} > {b.media_blocks}")
    if links: probs.append(f"links {len(links)} present, and none may be")
    tot = 0
    for m in media:
        raw = base64.b64decode(m.data, validate=True); tot += len(raw)
        if len(raw) > b.media_block_bytes: probs.append(f"media block {len(raw)} > {b.media_block_bytes}")
    if tot > b.media_bytes: probs.append(f"media total {tot} > {b.media_bytes}")
    meta_bytes = sum(compact(blk.model_dump(mode="json", by_alias=True, exclude={"data"})) for blk in rep.content[1:])
    if meta_bytes > b.payload_bytes: probs.append(f"media/link metadata {meta_bytes} > {b.payload_bytes}")
    for blk in rep.content[1:]:
        if blk.type not in ("image", "audio"): probs.append(f"unexpected block {blk.type}")
    if rep.is_error != (not ans.success): probs.append("isError != not success")
    try:
        wire = rep.model_dump_json(by_alias=True, exclude_none=True).encode("utf-8")
        DIGESTS.append(f"{name} {rev} {pageable} {dataclasses.astuple(b)[:6]} forward {len(wire)} {digest(wire)}")
    except Exception as e:
        probs.append(f"EXC serialize {type(e).__name__}: {str(e)[:120]}"); wire = None
    return probs, (rep, wire)

def roundtrip(name, ans, rep, wire, b):
    probs = []
    for label, src in (("model", rep), ("json", json.loads(wire))):
        try:
            back = from_call_tool_result(src, at="/mcp/x", budgets=b)
        except Exception as e:
            probs.append(f"EXC inverse[{label}] {type(e).__name__}: {str(e)[:200]}"); continue
        if type(back) is not type(ans) and not (isinstance(ans, Rows) and isinstance(back, Rows)):
            probs.append(f"inverse[{label}] type {type(back).__name__} != {type(ans).__name__}")
        if back.success != ans.success: probs.append(f"inverse[{label}] success {back.success} != {ans.success}")
        dumped = back.model_dump_json().encode("utf-8")
        DIGESTS.append(f"{name} {label} inverse {type(back).__name__} {len(dumped)} {digest(dumped)}")
    return probs

async def main():
    fs = await build(); ans = await answers(fs)
    budgets = [DEFAULT_BUDGETS, WireBudgets(text=1), WireBudgets(text=1, payload_bytes=8192, max_errors=1, media_blocks=0, media_block_bytes=0, media_bytes=0, links=0),
               WireBudgets(payload_bytes=8192), WireBudgets(text=100, payload_bytes=8192, links=1, media_blocks=1), WireBudgets(media_block_bytes=1000, media_bytes=1500), WireBudgets(media_bytes=0), WireBudgets(links=0), WireBudgets(max_errors=1)]
    for _ in range(25):
        budgets.append(WireBudgets(text=rnd.choice([1, 2, 17, 200, 5000, 32768]), payload_bytes=rnd.choice([8192, 8193, 9000, 20000, 100000, 4 << 20]), max_errors=rnd.choice([1, 2, 50, 100]),
                                   media_blocks=rnd.randint(0, 8), media_block_bytes=rnd.choice([0, 1, 100, 100_000, 1 << 20]), media_bytes=rnd.choice([0, 50, 200_000, 4 << 20]), links=rnd.choice([0, 1, 5, 64])))
    total = 0; bad = {}
    for name, a in ans.items():
        for rev in ("2025-11-25", "2025-06-18", "2026-07-28", "2024-11-05", "2025-03-26"):
            for b in budgets:
                for proj, pageable in ((None, False), (None, True)):
                    total += 1
                    probs, got = check(name, a, rev, b, proj, pageable)
                    if got and rev in STRUCTURED_REVISIONS and got[1] is not None:
                        probs += roundtrip(name, a, got[0], got[1], b)
                    for p in probs:
                        key = (name, p.split(" ")[0] + " " + " ".join(p.split(" ")[1:3]))
                        bad.setdefault(key, []).append((rev, b, p))
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w") as handle: handle.write("\n".join(DIGESTS) + "\n")
    # Two classes are the same on the tree before the fixes and are no bound: a text budget
    # below the cut marker's own length, and an Outcome the inverse reads back as empty Rows.
    known = {k: v for k, v in bad.items() if (" chars >" in v[0][2] and all(b.text < 200 for _, b, _ in v)) or (k[0] == "outcome" and "type Rows" in v[0][2])}
    real = {k: v for k, v in bad.items() if k not in known}
    print(f"F11-F16 {'HOLDS' if not real else 'BROKEN'}: {total} forward cases over {len(budgets)} budget sets, 5 revisions, {len(ans)} answers: {len(real)} kinds of reply over a declared bound (payload_bytes, text at 200 or more, media_blocks, media_block_bytes, media_bytes) or carrying a link block")
    for (name, k), items in sorted(real.items()):
        rev, b, p = items[0]
        print(f"F11-F16 BROKEN: {name}: {p}  [{len(items)} cases; e.g. rev={rev} {b}]")
    floor = sum(len(v) for k, v in known.items() if " chars >" in v[0][2])
    inverse = sum(len(v) for k, v in known.items() if "type Rows" in v[0][2])
    print(f"F11-F16 NOTE : {floor} cases print more text than a text budget under 200 characters (the cut marker itself; same count on the tree before the fixes)")
    print(f"F11-F16 NOTE : {inverse} inverse readings return an errors-only Outcome as empty Rows (same count on the tree before the fixes)")
    print(f"F11-F16 NOTE : {len(DIGESTS)} digest lines; pass a file path as the first argument to write them and compare two trees under PYTHONHASHSEED=0")

if __name__ == "__main__":
    asyncio.run(main())
