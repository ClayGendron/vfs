"""A stream holding a NUL saved as bytes, a kernel-cut reply drawn again per stream, and a failed save cut again.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_4_a_nul_a_reply_drawn_again_and_a_failed_save_on_each_engine.py

It drives the public API of ``dev`` as it is, on a SQLite file in a temporary directory and on the
scratch Postgres 16 at ``host=/var/run/postgresql port=15419``, in the schema ``probe_part_4_amend``,
which it drops first and last; pgvector is installed inside that schema, so the drop removes it.

The cut this part decides is not on ``dev``. It is stood in for by the functions below, which use the
renderer's own pieces (``cut_body``, the marker's words): ``shares`` is the rule of decision 2,
``cut_stream`` the cut of decision 3 with the marker reserved at its widest and its counts taken
against the whole stream, ``reply_cut`` both together, and ``draw`` the cut of a reply drawn again
with a budget, as the amended ``fit_run`` makes it; ``project`` is the served projection's choice of
path, with today's floor of one joined marker and with the floor of round 2. A folder is made by the system authority and
``ann`` is granted ``read_write`` there, which stands in for part 3's right that is never stored; the
file system's permissions hold ``/tmp/a/ro`` at ``read``, so a save there is refused for its rights.
Each save is one ``write`` with ``if_absent=True`` and ``parents=True``, by ann. Statements are
counted with SQLAlchemy's ``before_cursor_execute`` event. Nothing is asserted: the output is the finding.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections import Counter
from pathlib import Path as FilePath
from typing import Any, NamedTuple

import psycopg
from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal
from vfs.permissions import read_write
from vfs.result_errors import ErrorKind
from vfs.results.cut import Body, cut_body
from vfs.mcp.reply import _SECTION_SEP, _count_printed_lines, _run_marker, clip_errors_text
from vfs.results.execution import LINE_HINT
from vfs.results.render import _marker, _printed_lines, _render_errors, render_errors
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
FOLDER = "/tmp/ann/thread-7"
SHORT = "/tmp/a/t7"
READ_ONLY = "/tmp/a/ro"
SCHEMA = "probe_part_4_amend"
LIBPQ = "host=/var/run/postgresql port=15419 user=postgres dbname=vfs"
POSTGRES_URL = "postgresql+psycopg://postgres@/vfs?host=/var/run/postgresql&port=15419"
REPLY = 32_768
STEM = "k5v2p7m3q4x4c3d2n6b2r7t5wa"
LINE_TAIL = ": narrow the command or redirect it to a file"
RARE = "quokkaword"


class Meter:
    """Counts the statements sent on one engine."""

    def __init__(self) -> None:
        self.words: Counter[str] = Counter()

    def __call__(self, conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        self.words[statement.lstrip().split(None, 1)[0].upper()] += 1

    def take(self) -> int:
        total = sum(self.words.values())
        self.words.clear()
        return total


class StreamCut(NamedTuple):
    head: str
    removed: int
    remaining: int
    text: str


# ---------------------------------------------------------------------------
# The stand-ins for decisions 2, 3 and 9 and the amended fit_run
# ---------------------------------------------------------------------------


def shares(out: int, err: int, budget: int) -> tuple[int, int]:
    """Decision 2: a stream of at most half is kept whole and the other takes the rest; else half each."""
    half = budget // 2
    if out <= half:
        return out, budget - out
    if err <= half:
        return budget - err, err
    return half, budget - half


def cut_stream(text: str, share: int, hint: str, removed_before: int = 0, rows_before: int = 0) -> StreamCut:
    """Decision 3: the first whole lines that fit the share less the marker at its widest, then the marker."""
    body = Body(_printed_lines(text), "")
    widest = _marker(removed_before + len(text), rows_before + len(body.blocks), hint)
    cut = cut_body(body, max(0, share - 1 - len(widest) - 1))
    removed = removed_before + len(text) - len(cut.text)
    remaining = rows_before + cut.rows_remaining
    marker = _marker(removed, remaining, hint)
    return StreamCut(cut.text, removed, remaining, f"{cut.text}{marker}\n")


def reply_cut(
    out: str, err: str, budget: int, hints: dict[str, str], saved: dict[str, tuple[int, int]], keep_longer: bool = True
) -> dict[str, StreamCut]:
    """Both streams by the shares; a saved stream is cut on its head, counted against the whole saved stream.

    With ``keep_longer``, the round-2 rule: a stream whose cut is not shorter than the stream is kept whole.
    """
    if len(out) + len(err) <= budget:
        return {}
    cuts: dict[str, StreamCut] = {}
    for name, text, share in zip(("stdout", "stderr"), (out, err), shares(len(out), len(err), budget), strict=True):
        if len(text) <= share:
            continue
        if name in saved:
            head = text[: text.rstrip("\n").rfind("\n") + 1]
            removed, rows = saved[name]
            cuts[name] = cut_stream(head, share, hints[name], removed, rows)
        else:
            cuts[name] = cut_stream(text, share, hints[name])
        if keep_longer and len(cuts[name].text) >= len(text):
            del cuts[name]
    return cuts


def draw(
    out: str,
    err: str,
    facts: str,
    budget: int,
    hints: dict[str, str],
    saved: dict[str, tuple[int, int]],
    keep_longer: bool = True,
) -> tuple[str, dict[str, StreamCut]]:
    """The amended fit_run: the facts are kept whole, and the streams share what is left by decision 2."""
    tail = f"\n{facts}" if facts else ""
    if len(out) + len(err) + len(tail) <= budget:
        return f"{out}{err}{tail}", {}
    cuts = reply_cut(out, err, max(0, budget - len(tail)), hints, saved, keep_longer)
    shown_out = cuts["stdout"].text if "stdout" in cuts else out
    shown_err = cuts["stderr"].text if "stderr" in cuts else err
    return f"{shown_out}{shown_err}{tail}", cuts


def project(out: str, err: str, rendered: str, room: int, per_stream_floor: bool) -> str:
    """The served projection's choice of path, as `_project_run` makes it, with its main path drawn per stream.

    Today's floor reserves one joined marker. The round-2 floor reserves the wider of that marker and one
    marker line, at its widest, for each stream the shares would cut in what the facts leave of the room.
    """
    output = out + err
    rows = _count_printed_lines(output)
    joined = len(_run_marker(len(output), rows, LINE_HINT)) if output else 0
    sep = len(_SECTION_SEP)
    floor = min(len(output), joined) + sep
    if per_stream_floor:
        streams_room = max(0, room - sep - len(rendered))
        each = 0
        if len(output) > streams_room:
            for text, share in zip((out, err), shares(len(out), len(err), streams_room), strict=True):
                if len(text) > share:
                    widest = _marker(len(text), len(_printed_lines(text)), "nothing was saved" + LINE_TAIL)
                    each += min(len(text), len(widest) + 1)
        floor = max(floor, each + sep)
    needs_clip = len(rendered) > room or (len(output) + sep + len(rendered) > room and len(rendered) + floor > room)
    if not needs_clip:
        hints = {name: "nothing was saved" + LINE_TAIL for name in ("stdout", "stderr")}
        return draw(out, err, rendered, room, hints, {})[0]
    if output and room > floor:
        clipped = clip_errors_text(rendered, room - floor)
        if len(output) + sep + len(clipped) <= room:
            return f"{output}{_SECTION_SEP}{clipped}"
        return f"{_run_marker(len(output), rows, LINE_HINT)}{_SECTION_SEP}{clipped}"
    return clip_errors_text(rendered, room)


def saved_hint(stream: str, path: str) -> str:
    return f"{stream} is saved whole in {path}"


def failed_hint(stream: str, kind: str) -> str:
    return f"{stream} was not saved ({kind}){LINE_TAIL}"


# ---------------------------------------------------------------------------
# The cases
# ---------------------------------------------------------------------------


def told(outcome: Any) -> str:
    if outcome.success:
        return "ok"
    return ", ".join(sorted({str(e.kind) for e in outcome.errors if e.severity == "error"})) or "failed"


async def nul_stream(fs: AsyncVirtualFileSystem, meter: Meter) -> None:
    print("### H1: a stream that holds U+0000, saved as `data`\n")
    blob = b"".join(b"row %d\x00x\n" % i for i in range(1, 20_000)) + f"{RARE}\n".encode()
    await fs.write(path=f"{FOLDER}/blob.bin", data=blob, authority=SYSTEM)
    line = await fs.cli(f"cat {FOLDER}/blob.bin", authority=ANN)
    stream = line.stdout
    print(f"- `cat` of a bytes file of 20,000 lines with a NUL on each, by ann: {len(stream):,} characters, NUL in it: {chr(0) in stream}")
    path = f"{FOLDER}/output/{STEM}.stdout.txt"
    cut = reply_cut(stream, line.stderr, REPLY, {"stdout": saved_hint("stdout", path)}, {})["stdout"]
    print(f"- the kernel's cut: head {len(cut.head):,} characters, reply stream {len(cut.text):,} <= {REPLY:,}: {len(cut.text) <= REPLY}; N={cut.removed:,}, R={cut.remaining:,}")
    meter.take()
    as_content = await fs.write(path=path, content=stream, if_absent=True, parents=True, authority=ANN)
    print(f"- the draft's save, as `content`: {told(as_content)}, {meter.take()} statements")
    as_data = await fs.write(path=path, data=stream.encode("utf-8"), if_absent=True, parents=True, authority=ANN)
    print(f"- the amended save, as `data` (the stream's UTF-8): {told(as_data)}, {meter.take()} statements")
    plain = (await fs.read(path, authority=ANN)).rows[0]
    asked = (await fs.read(path, columns=frozenset({"data"}), authority=ANN)).rows[0]
    print(f"- read back by ann with no `columns`: source {plain.source!r}, content {plain.content!r}, data {plain.data!r}")
    print(f"- read back by ann with `columns={{'data'}}`: data equals the stream's UTF-8: {asked.data == stream.encode()}")
    cat = await fs.cli(f"cat {path}", authority=ANN)
    print(f"- `cat` of the saved file equals the stream: {cat.stdout == stream}")
    tail = await fs.cli(f"tail -n {cut.remaining} {path}", authority=ANN)
    print(f"- `tail -n {cut.remaining}` of it equals the rows the reply left out: {tail.stdout == stream[len(cut.head):]}")
    count = await fs.cli(f"wc -l < {path}; grep -c {RARE} {path}; sed -n 3p {path}", authority=ANN)
    print(f"- `wc -l`, `grep -c {RARE}` and `sed -n 3p` of it: {count.stdout!r}")
    print()


async def replaced_bytes(fs: AsyncVirtualFileSystem, meter: Meter) -> None:
    print("### H1: a stream with bytes that are not UTF-8, saved as `content`\n")
    blob = b"".join(b"r%d \xff\xfe end\n" % i for i in range(1, 6_000))
    await fs.write(path=f"{FOLDER}/latin.bin", data=blob, authority=SYSTEM)
    line = await fs.cli(f"cat {FOLDER}/latin.bin", authority=ANN)
    stream = line.stdout
    path = f"{FOLDER}/output/latin{STEM[5:]}.stdout.txt"
    cut = reply_cut(stream, line.stderr, REPLY, {"stdout": saved_hint("stdout", path)}, {})["stdout"]
    meter.take()
    saved = await fs.write(path=path, content=stream, if_absent=True, parents=True, authority=ANN)
    print(f"- {len(blob):,} bytes printed, {len(stream):,} characters in the `Run`, U+FFFD in it: {chr(0xFFFD) in stream}; saved as `content`: {told(saved)}, {meter.take()} statements")
    back = await fs.read(path, authority=ANN)
    print(f"- read back equals the reply's stream: {back.rows[0].content == stream}; its UTF-8 is {len(stream.encode()):,} bytes for {len(blob):,} printed")
    tail = await fs.cli(f"tail -n {cut.remaining} {path}", authority=ANN)
    print(f"- `tail -n {cut.remaining}` equals the rows the reply left out: {tail.stdout == stream[len(cut.head):]}")
    print()


async def drawn_again(fs: AsyncVirtualFileSystem) -> None:
    print("### H2: a kernel-cut reply drawn again with a budget, per stream\n")
    line = await fs.cli("seq 1 100000", limits={"output_bytes": 100_000}, authority=ANN)
    print(f"- `seq 1 100000` with output_bytes 100,000: stdout {len(line.stdout):,}, stderr {line.stderr!r}, status {line.exit_code}, facts {len(line.errors)}")
    path = f"{FOLDER}/output/seq{STEM[3:]}.stdout.txt"
    cuts = reply_cut(line.stdout, line.stderr, REPLY, {"stdout": saved_hint("stdout", path)}, {})
    kernel = cuts["stdout"]
    await fs.write(path=path, content=line.stdout, if_absent=True, parents=True, authority=ANN)
    reply_out, reply_err = kernel.text, line.stderr
    print(f"- the kernel's reply: stdout {len(reply_out):,} + stderr {len(reply_err)} = {len(reply_out) + len(reply_err):,} <= {REPLY:,}; stderr kept whole: {'stderr' not in cuts}")
    facts = _render_errors(list(line.errors))
    whole_reply = line.model_copy(update={"stdout": reply_out})
    today = whole_reply.to_str(budget=REPLY)
    print(f"- today's `to_str(budget=32768)` of that reply: {len(today):,} characters; stderr line in it: {line.stderr.strip() in today}; the path in it: {path in today}")
    for label, budget in (("32,768, `to_str`", REPLY), ("32,768 less the served status line", REPLY - len("[exit status: 137]") - 1), ("8,000", 8_000)):
        text, again = draw(reply_out, reply_err, facts, budget, {"stdout": saved_hint("stdout", path), "stderr": "nothing"}, {"stdout": (kernel.removed, kernel.remaining)})
        out = again.get("stdout")
        rest_ok = None
        if out is not None:
            tail = await fs.cli(f"tail -n {out.remaining} {path}", authority=ANN)
            rest_ok = tail.stdout == line.stdout[len(out.head):]
        print(f"- drawn again at {label}: {len(text):,} <= {budget:,}: {len(text) <= budget}; stderr line kept: {line.stderr.strip() in text}; path named: {path in text}; `tail -n R` of the file equals what the text left out: {rest_ok}")
    both = await fs.cli("seq 1 30000; seq 1 30000 >&2", authority=ANN)
    paths = {name: f"{FOLDER}/output/two{STEM[3:]}.{name}.txt" for name in ("stdout", "stderr")}
    hints = {name: saved_hint(name, p) for name, p in paths.items()}
    kernel_cuts = reply_cut(both.stdout, both.stderr, REPLY, hints, {})
    await fs.write([Entry(path=paths[n], content=getattr(both, n)) for n in paths], if_absent=True, parents=True, authority=ANN)
    reply = {n: kernel_cuts[n].text for n in paths}
    print(f"- both streams past half: the kernel's reply {len(reply['stdout']):,} + {len(reply['stderr']):,} = {sum(map(len, reply.values())):,}")
    text, again = draw(reply["stdout"], reply["stderr"], "", 12_000, hints, {n: (kernel_cuts[n].removed, kernel_cuts[n].remaining) for n in paths})
    checks = []
    for name, cut in again.items():
        tail = await fs.cli(f"tail -n {cut.remaining} {paths[name]}", authority=ANN)
        checks.append(f"{name} `tail -n {cut.remaining}` exact: {tail.stdout == getattr(both, name)[len(cut.head):]}")
    print(f"- drawn again at 12,000: {len(text):,} <= 12,000: {len(text) <= 12_000}; both paths named: {all(p in text for p in paths.values())}; {'; '.join(checks)}")
    print()


async def failed_saves(fs: AsyncVirtualFileSystem) -> None:
    print("### H3: a save that fails, its reply cut again with the not-saved hint\n")
    await fs.mkdir(SHORT, parents=True, authority=SYSTEM)
    await fs.grant(SHORT, "ann", "read_write", authority=SYSTEM)
    stream = "".join(f"{i}\n" for i in range(1, 40_000))
    path = f"{SHORT}/output/{STEM}.stdout.txt"
    first = await fs.write(path=path, content="x\n", if_absent=True, parents=True, authority=ANN)
    attempts = {
        "a name that stands": await fs.write(path=path, content=stream, if_absent=True, parents=True, authority=ANN),
        "a folder the permissions hold at `read`": await fs.write(path=f"{READ_ONLY}/output/{STEM}.stdout.txt", content=stream, if_absent=True, parents=True, authority=ANN),
    }
    await fs.write(path=f"{SHORT}/x/output", content="a file\n", parents=True, authority=ANN)
    attempts["`output` that is a file"] = await fs.write(path=f"{SHORT}/x/output/{STEM}.stdout.txt", content=stream, if_absent=True, parents=True, authority=ANN)
    print(f"- the first save: {told(first)}")
    print("\n| failed save | kind | the draft: hint swapped, stream characters | over the share | amended: cut again, stream characters | within 32,768 |")
    print("|---|---|---|---|---|---|")
    saved = saved_hint("stdout", path)
    kernel = reply_cut(stream, "", REPLY, {"stdout": saved}, {})["stdout"]
    for label, outcome in attempts.items():
        kind = str(next((e.kind for e in outcome.errors if e.severity == "error"), "none: the write landed"))
        swapped = kernel.text.replace(saved, failed_hint("stdout", kind))
        again = reply_cut(stream, "", REPLY, {"stdout": failed_hint("stdout", kind)}, {})["stdout"]
        print(f"| {label} | `{kind}` | {len(swapped):,} | {len(swapped) - REPLY} | {len(again.text):,} | {len(again.text) <= REPLY} |")
    widest = max((str(k) for k in ErrorKind), key=len)
    worst = max(len(reply_cut(stream, "", REPLY, {"stdout": failed_hint("stdout", str(k))}, {})["stdout"].text) for k in ErrorKind)
    two = max(
        sum(len(c.text) for c in reply_cut(stream, stream, REPLY, {n: failed_hint(n, str(k)) for n in ("stdout", "stderr")}, {}).values())
        for k in ErrorKind
    )
    print(f"\n- every kind of {len(ErrorKind)}, the widest `{widest}`, cut again: one stream at most {worst:,}; both streams cut at most {two:,}")
    pair = [
        Entry(path=f"{SHORT}/output/p{STEM[1:]}.stdout.txt", content=stream),
        Entry(path=path.replace(".stdout.", ".stderr."), data=b"a\x00b\n"),
    ]
    await fs.write(path=pair[1].path, content="x\n", authority=ANN)
    refused = await fs.write(pair, if_absent=True, parents=True, authority=ANN)
    first_left = (await fs.read(pair[0].path, authority=ANN)).rows
    print(f"- two entries in one save, the second's name standing: {told(refused)}; the first written: {bool(first_left)}")
    mixed = await fs.write(
        [Entry(path=f"{SHORT}/output/m{STEM[1:]}.stdout.txt", content=stream), Entry(path=f"{SHORT}/output/m{STEM[1:]}.stderr.txt", data=b"a\x00b\n")],
        if_absent=True,
        parents=True,
        authority=ANN,
    )
    print(f"- two entries in one save, one `content` and one `data`: {told(mixed)}")
    print()


async def round_two(fs: AsyncVirtualFileSystem) -> None:
    print("### Round 2, L8: a run of two short streams and a fact drawn at every budget\n")
    short = await fs.cli("printf 'a%.0s' $(seq 1 59); echo; echo err-line >&2; cat /missing", authority=ANN)
    facts = _render_errors(list(short.errors))
    whole = f"{short.stdout}{short.stderr}\n{facts}"
    print(f"- the run: stdout {len(short.stdout)}, stderr {len(short.stderr)}, facts {len(facts)}, whole text {len(whole)}")
    hints = {name: "nothing was saved" + LINE_TAIL for name in ("stdout", "stderr")}
    for label, keep in (("without the round-2 rule", False), ("with the round-2 rule", True)):
        longer = over = 0
        widest_gain = 0
        for budget in range(1, len(whole) + 2):
            text, _ = draw(short.stdout, short.stderr, facts, budget, hints, {}, keep)
            widest_gain = max(widest_gain, len(text) - len(whole))
            longer += len(text) > len(whole)
            # The marker lines the shares would draw, whether or not a stream is then kept whole.
            markers = sum(len(c.text) - len(c.head) for c in draw(short.stdout, short.stderr, facts, budget, hints, {}, False)[1].values())
            over += len(text) > budget and budget >= len(facts) + 1 + markers
        print(f"- {label}: budgets 1 to {len(whole) + 1}; drawn text longer than the whole text at {longer} budgets, by at most {widest_gain}; longer than a budget the facts and the marker lines of every stream past its share fit at {over}")
    print()
    print("### Round 2, L9: the projection's floor with a marker for each stream the shares cut\n")
    long = await fs.cli("seq 1 3000; seq 1 3000 >&2; cat /m1 /m2 /m3", authority=ANN)
    rendered = render_errors(list(long.errors))
    output = long.stdout + long.stderr
    joined = len(_run_marker(len(output), _count_printed_lines(output), LINE_HINT))
    room = len(rendered) + joined + len(_SECTION_SEP)
    print(f"- the run: stdout {len(long.stdout):,}, stderr {len(long.stderr):,}, facts {len(rendered)}; one joined marker {joined}; a room of {room}, the facts and one marker")
    for label, per_stream in (("today's floor, one joined marker", False), ("the round-2 floor", True)):
        text = project(long.stdout, long.stderr, rendered, room, per_stream)
        print(f"- {label} at that room: text {len(text)} <= {room}: {len(text) <= room}; markers drawn: {text.count('[output truncated: ')}")
    for label, per_stream in (("today's floor", False), ("the round-2 floor", True)):
        past = [r for r in range(len(rendered), len(rendered) + 600) if len(project(long.stdout, long.stderr, rendered, r, per_stream)) > r]
        print(f"- {label}, every room from {len(rendered)} to {len(rendered) + 599}: rooms the text passes: {len(past)}" + (f", from {past[0]} to {past[-1]}" if past else ""))
    print()


async def run(engine_name: str, storage: Any) -> None:
    fs = AsyncVirtualFileSystem(storage=storage, permissions=read_write(read=[READ_ONLY]))
    meter = Meter()
    event.listen(storage.engine.sync_engine, "before_cursor_execute", meter)
    try:
        print(f"## {engine_name}\n")
        await fs.mkdir(FOLDER, parents=True, authority=SYSTEM)
        await fs.grant(FOLDER, "ann", "read_write", authority=SYSTEM)
        await fs.write(path=f"{FOLDER}/warm.txt", content="x\n", authority=ANN)
        await nul_stream(fs, meter)
        await replaced_bytes(fs, meter)
        await drawn_again(fs)
        await failed_saves(fs)
        await round_two(fs)
    finally:
        event.remove(storage.engine.sync_engine, "before_cursor_execute", meter)
        await fs.close()


def drop_schema() -> None:
    with psycopg.connect(LIBPQ, autocommit=True) as connection:
        connection.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


def make_schema() -> None:
    with psycopg.connect(LIBPQ, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {SCHEMA}")
        connection.execute(f"CREATE EXTENSION IF NOT EXISTS vector SCHEMA {SCHEMA}")


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        await run("SQLite, a file", SQLiteStorage(path=FilePath(directory) / "probe.db"))
    drop_schema()
    make_schema()
    try:
        await run("Postgres 16", PostgresStorage(url=POSTGRES_URL, schema=SCHEMA))
    finally:
        drop_schema()
    print(f"The schema {SCHEMA} was dropped.")


asyncio.run(main())
