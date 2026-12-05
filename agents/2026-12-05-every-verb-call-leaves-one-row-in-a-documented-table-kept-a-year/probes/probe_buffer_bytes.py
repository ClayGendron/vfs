"""What a waiting row of the log holds in the interpreter, at its widest, and the buffer's worst case.

Run with ``uv run --no-sync python probe_buffer_bytes.py``. No database is reached.

It measures, with ``tracemalloc``, the bytes held by rows of the decided shape
(37 columns, with ``entry_id``) at their widest: every path column full, 16
paths in ``paths`` cut at 2,048 characters, and, for a row with text, five
values of 8,192 characters (``arguments``, ``line``, ``stdout``, ``stderr``,
``error_message``). Each is measured at three widths of text, since the
interpreter stores a whole string at one, two or four bytes a character by its
widest character: ASCII, one character of U+0100 to U+FFFF in each value, and
one character past U+FFFF in each value. ``subjects`` is measured shared by
every row (one caller, as the cache of decision 6 shares it) and as a string
of each row's own (every row a different caller with 64 subjects of 255
characters). The buffer's totals are arithmetic from the measured rows.
"""

from __future__ import annotations

import json
import tracemalloc
from datetime import UTC, datetime

from ulid import ULID

LOG_TEXT_CHARS = 8_192
LOG_PATHS = 16
LOG_PATHS_CHARS = 2_048
BEHIND_CAPACITY = 16_384
FLUSH_ROWS = 1_024
SAMPLE = 256

WIDTHS = {
    "ASCII": "",
    "one character of U+0100 to U+FFFF in each value (an em dash)": "—",
    "one character past U+FFFF in each value (an emoji)": "\U0001f600",
}


def text_of(width: str, length: int, salt: int) -> str:
    """A fresh string of *length* characters whose widest character is *width*'s, unique by *salt*."""
    body = f"{salt:08d}" + "x" * length
    return (width + body)[:length]


def subjects_of(width: str, salt: int) -> str:
    names = sorted(text_of(width, 255, salt * 100 + n) for n in range(64))
    return json.dumps(names, ensure_ascii=False, separators=(",", ":"))


SHARED_SUBJECTS = {label: subjects_of(width, 0) for label, width in WIDTHS.items()}


def row(width_label: str, salt: int, *, text: bool, own_subjects: bool) -> dict[str, object]:
    width = WIDTHS[width_label]
    paths = json.dumps([text_of(width, 1023, salt * 100 + n) for n in range(LOG_PATHS)], ensure_ascii=False)
    paths = paths[: LOG_PATHS_CHARS - 1] + "]"
    one_k = [text_of(width, 1024, salt * 10 + n) for n in range(3)]
    clip = [text_of(width, LOG_TEXT_CHARS, salt * 10 + n) for n in range(5)] if text else [None] * 5
    return {
        "call_id": str(ULID()), "parent_call_id": str(ULID()), "started_at": datetime.now(UTC),
        "elapsed_ns": 1_234_567_890, "verb": "move", "status": "error", "error_kind": "vfs.permission_denied",
        "exit_code": None, "rows": 10_000, "rows_changed": 9_999,
        "actor": text_of(width, 255, salt), "actor_kind": "service", "provenance": "edge",
        "subjects": subjects_of(width, salt) if own_subjects else SHARED_SUBJECTS[width_label],
        "owner_key": "0" * 64, "source_identity": text_of(width, 255, salt + 1),
        "mount": one_k[0], "mounts": 1, "path": one_k[1], "target": one_k[2], "path_count": 10_000, "paths": paths,
        "session_id": text_of(width, 255, salt + 2), "turn_id": text_of(width, 255, salt + 3),
        "job_id": "j" * 32, "request_key": text_of(width, 255, salt + 4),
        "arguments": clip[0], "line": clip[1], "stdout": clip[2], "stderr": clip[3],
        "stdout_chars": 1_000_000, "stderr_chars": 1_000_000, "error_message": clip[4],
        "clipped": True, "version": 123_456, "vid": "a" * 20, "entry_id": str(ULID()),
    }


def held(width_label: str, *, text: bool, own_subjects: bool) -> float:
    tracemalloc.start()
    before = tracemalloc.get_traced_memory()[0]
    rows = [row(width_label, salt, text=text, own_subjects=own_subjects) for salt in range(SAMPLE)]
    after = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()
    assert len(rows) == SAMPLE
    return (after - before) / SAMPLE


def main() -> None:
    print("== bytes held by one waiting row at its widest, measured over", SAMPLE, "rows")
    sizes: dict[tuple[str, bool, bool], float] = {}
    for label in WIDTHS:
        for own in (False, True):
            for text in (False, True):
                size = held(label, text=text, own_subjects=own)
                sizes[(label, text, own)] = size
                who = "its own subjects" if own else "subjects shared"
                kind = "with five values of 8,192" if text else "without text"
                print(f"   {label}, {kind}, {who}: {size:,.0f} bytes")
    print("== the buffer's worst case (arithmetic from the rows above)")
    held_rows = BEHIND_CAPACITY + FLUSH_ROWS
    for label in WIDTHS:
        for own in (False, True):
            with_text = sizes[(label, True, own)]
            without = sizes[(label, False, own)]
            total = FLUSH_ROWS * with_text + (held_rows - FLUSH_ROWS) * without
            who = "every row a different caller" if own else "one caller"
            print(f"   {label}, {who}: {held_rows:,} rows, {FLUSH_ROWS:,} with text: {total / 2**20:,.0f} MiB")
    print("== the same with no row shed, every one of the 17,408 rows with text (arithmetic)")
    for label in WIDTHS:
        for own in (False, True):
            who = "every row a different caller" if own else "one caller"
            total = held_rows * sizes[(label, True, own)]
            print(f"   {label}, {who}: {total / 2**30:,.2f} GiB")


if __name__ == "__main__":
    main()
