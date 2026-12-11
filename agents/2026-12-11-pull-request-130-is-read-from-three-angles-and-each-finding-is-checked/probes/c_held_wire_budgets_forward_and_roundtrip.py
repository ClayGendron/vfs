"""Held battery: to_call_tool_result under 7,140 combinations of answer, revision and WireBudgets, then the inverse.

Expected: structured bytes, media counts and media bytes stay inside the budgets. The problems it lists were each refuted:
text overruns only when the budget is smaller than the cut marker (declared), and the link-metadata line is a metric of this script.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
"""Forward projection budget fuzz + inverse roundtrip."""
import asyncio, sys, os, json, random, base64, traceback
sys.path.insert(0, os.getcwd())
import mcp_types
from vfs import AsyncVirtualFileSystem, InMemoryStorage, Entry
from vfs.authority import Authority, Principal
from vfs.mcp.adapter import to_call_tool_result, from_call_tool_result, WireBudgets, DEFAULT_BUDGETS, STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS
from vfs.results import Run, Rows, Outcome, classified, ErrorKind, refused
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
    if len(links) > b.links: probs.append(f"links {len(links)} > {b.links}")
    tot = 0
    for m in media:
        raw = base64.b64decode(m.data, validate=True); tot += len(raw)
        if len(raw) > b.media_block_bytes: probs.append(f"media block {len(raw)} > {b.media_block_bytes}")
    if tot > b.media_bytes: probs.append(f"media total {tot} > {b.media_bytes}")
    meta_bytes = sum(compact(blk.model_dump(mode="json", by_alias=True, exclude={"data"})) for blk in rep.content[1:])
    if meta_bytes > b.payload_bytes: probs.append(f"media/link metadata {meta_bytes} > {b.payload_bytes}")
    for blk in rep.content[1:]:
        if blk.type not in ("image", "audio", "resource_link"): probs.append(f"unexpected block {blk.type}")
    if rep.is_error != (not ans.success): probs.append("isError != not success")
    try:
        wire = rep.model_dump_json(by_alias=True, exclude_none=True).encode("utf-8")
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
    print("cases", total, "distinct problems", len(bad))
    for (name, k), items in sorted(bad.items()):
        rev, b, p = items[0]
        print(f"- {name}: {p}  [{len(items)} cases; e.g. rev={rev} {b}]")
    for n, a in ans.items(): print("  ans", n, type(a).__name__, a.success, len(getattr(a, "rows", []) or []), len(a.errors))
asyncio.run(main())
