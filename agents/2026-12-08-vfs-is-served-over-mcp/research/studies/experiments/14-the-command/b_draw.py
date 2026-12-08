"""Probe B: the progress lines can be drawn from spec 4's progress events alone, by pure functions.

The events are scripted in the shape of spec 4's ScanProgress (phase, first, files_total, files_done),
each with the seconds since the pass began, as an injected clock would give them. Nothing reads a clock.
Questions, each answered by a block of b_draw.out:
1. Which lines does the tutorial's three-file folder print, on a terminal and off one?
2. What does a first read of 98,210 files print, with events at spec 4's strides of 5,000 files read?
3. What does a later start with nothing changed print, on a terminal and off one?
4. What does the bar line become at widths 80, 40, 24 and 12?
5. Do the two block characters encode in UTF-8 and fail in cp1252, so that a fallback is needed?
Run: uv run python b_draw.py > b_draw.out 2>&1
"""

from typing import NamedTuple

BAR_CELLS = 20
NARROW_BAR_CELLS = 10
RATE_AFTER_SECONDS = 1.0
LATER_START_BAR_SECONDS = 1.0
PLAIN_LINE_SECONDS = 5.0


class Event(NamedTuple):
    at: float
    phase: str
    first: bool
    files_total: int | None
    files_done: int
    new: int = 0
    changed: int = 0
    deleted: int = 0


def duration(seconds: float) -> str:
    if seconds < 10:
        return f"{seconds:.1f}s"
    whole = int(seconds)
    if whole < 60:
        return f"{whole}s"
    if whole < 3600:
        return f"{whole // 60}m {whole % 60:02d}s"
    return f"{whole // 3600}h {whole % 3600 // 60:02d}m"


def share(done: int, total: int) -> int:
    return 100 if total <= done else 100 * done // total


def bar(done: int, total: int, cells: int, full: str, empty: str) -> str:
    filled = cells if total <= done else cells * done // total
    return full * filled + empty * (cells - filled)


def bar_line(done: int, total: int | None, rate: int | None, width: int, full: str = "█", empty: str = "░") -> str:
    shown_total = max(total or 0, done)
    count = f"{done:,} of {shown_total:,} files"
    pct = f"{share(done, shown_total)}%"
    tail = f"  {rate:,} files/s" if rate is not None else ""
    room = width - 1
    for cells, with_rate in ((BAR_CELLS, True), (BAR_CELLS, False), (NARROW_BAR_CELLS, False), (0, False)):
        drawn = f"  {bar(done, shown_total, cells, full, empty)}" if cells else ""
        line = f"{drawn}  {count}  {pct}{tail if with_rate else ''}"
        if len(line) <= room:
            return line
    return line[:room]


def plain_line(done: int, total: int) -> str:
    shown_total = max(total, done)
    return f"vfs: indexing {done:,} of {shown_total:,} files ({share(done, shown_total)}%)"


def terminal(events: list[Event], folder: str, width: int) -> list[str]:
    """Each frame written, with '\\r' for a redraw in place; the last frame of a run is what stays."""
    frames: list[str] = []
    began_compare = None
    shown = False
    for event in events:
        if event.phase == "count" and event.first and not shown:
            frames.append(f"vfs: indexing {folder}\n")
            shown = True
        if event.phase == "compare":
            if began_compare is None:
                began_compare = (event.at, event.files_done)
            if not event.first and event.at < LATER_START_BAR_SECONDS:
                continue
            if not shown:
                frames.append(f"vfs: checking {folder} against .vfs/storage.db\n")
                shown = True
            elapsed = event.at - began_compare[0]
            rate = int((event.files_done - began_compare[1]) / elapsed) if elapsed >= RATE_AFTER_SECONDS else None
            frames.append("\r" + bar_line(event.files_done, event.files_total, rate, width))
        if event.phase == "index":
            frames.append("\r" + bar_line(event.files_done, event.files_total, None, width) + "\n")
            frames.append("\r  building the search index")
        if event.phase == "done":
            if event.first:
                frames.append("\r" + " " * 28 + "\r")
                frames.append(f"vfs: indexed {event.files_done:,} files into .vfs/storage.db in {duration(event.at)}\n")
            else:
                if shown:
                    frames.append("\r" + bar_line(event.files_done, event.files_total, None, width) + "\n")
                frames.append(
                    f"vfs: checked {event.files_done:,} files against .vfs/storage.db: "
                    f"{event.changed} changed, {event.new} new, {event.deleted} deleted\n"
                )
    return frames


def plain(events: list[Event], folder: str) -> list[str]:
    lines: list[str] = []
    last = None
    in_index_since = None
    for event in events:
        if event.phase == "count" and event.first and not lines:
            lines.append(f"vfs: indexing {folder}")
            last = event.at
        if event.phase == "compare" and event.first and last is not None and event.at - last >= PLAIN_LINE_SECONDS:
            lines.append(plain_line(event.files_done, event.files_total or 0))
            last = event.at
        if event.phase == "index":
            in_index_since = event.at
        if event.phase == "done":
            if in_index_since is not None and event.at - in_index_since >= PLAIN_LINE_SECONDS:
                lines.append(f"(a ticker at {in_index_since + PLAIN_LINE_SECONDS:.0f}s) vfs: building the search index")
            if event.first:
                lines.append(f"vfs: indexed {event.files_done:,} files into .vfs/storage.db in {duration(event.at)}")
            else:
                lines.append(
                    f"vfs: checked {event.files_done:,} files against .vfs/storage.db: "
                    f"{event.changed} changed, {event.new} new, {event.deleted} deleted"
                )
    return lines


def show(title: str, frames: list[str]) -> None:
    print(f"--- {title}")
    for frame in frames:
        print(repr(frame))
    screen = "".join(frames)
    print("  what stays on the screen:")
    for row in screen.split("\n"):
        print("  | " + row.split("\r")[-1].rstrip())


FOLDER = "/home/ada/handbook"
tutorial = [
    Event(0.0, "count", True, None, 0),
    Event(0.01, "compare", True, 3, 0),
    Event(0.05, "compare", True, 3, 3, new=3),
    Event(0.05, "index", True, 3, 3, new=3),
    Event(0.25, "done", True, 3, 3, new=3),
]
# 98,210 files read at 1,100 a second in strides of 5,000, then an index pass at 255 files a second.
large = [Event(0.0, "count", True, None, 0), Event(0.4, "count", True, None, 50_000), Event(0.8, "compare", True, 98_210, 0)]
done = 0
while done < 98_210:
    done = min(done + 5_000, 98_210)
    large.append(Event(0.8 + done / 1_100, "compare", True, 98_210, done, new=done))
read_end = 0.8 + 98_210 / 1_100
large.append(Event(read_end, "index", True, 98_210, 98_210, new=98_210))
large.append(Event(read_end + 98_210 / 255, "done", True, 98_210, 98_210, new=98_210))
later = [
    Event(0.0, "compare", False, 2_032, 0),
    Event(0.03, "compare", False, 2_032, 2_032, changed=3, new=1),
    Event(0.06, "done", False, 2_032, 2_032, changed=3, new=1),
]

show("1. tutorial, terminal, width 80", terminal(tutorial, FOLDER, 80))
print("--- 1. tutorial, off a terminal")
for line in plain(tutorial, FOLDER):
    print("  | " + line)
show("2. 98,210 files, terminal, width 80 (frames 0 to 6 and the last 4)", terminal(large, FOLDER, 80)[:7])
print("  ... and the last frames:")
for frame in terminal(large, FOLDER, 80)[-4:]:
    print(repr(frame))
print("--- 2. 98,210 files, off a terminal")
for line in plain(large, FOLDER):
    print("  | " + line)
show("3. later start, terminal, width 80", terminal(later, FOLDER, 80))
print("--- 3. later start, off a terminal")
for line in plain(later, FOLDER):
    print("  | " + line)
print("--- 4. the bar line at each width, 60,000 of 98,210 files at 1,104 files/s")
for width in (80, 40, 24, 12):
    line = bar_line(60_000, 98_210, 1_104, width)
    print(f"  width {width:2d}, {len(line):2d} characters: {line!r}")
print("--- 4b. the page's sample figures, 1,240 of 2,032 at 318 files/s, width 80")
print("  " + repr(bar_line(1_240, 2_032, 318, 80)))
print("--- 5. encodings")
for encoding in ("utf-8", "cp1252", "ascii"):
    try:
        "█░".encode(encoding)
        print(f"  {encoding}: encodes")
    except UnicodeEncodeError as error:
        print(f"  {encoding}: {type(error).__name__}")
print("--- durations")
for seconds in (0.25, 6.4, 42.0, 474.4, 39_600.0):
    print(f"  {seconds} -> {duration(seconds)}")
