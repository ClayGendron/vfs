"""A prototype of the cut, the marker reservation and resume_key, run on the tree at 52e28207's renderer output."""
from typing import NamedTuple

from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import Rows


class Block(NamedTuple):
    text: str
    rows: int
    paths: tuple[str, ...]


def cut(blocks, separator, allowance):
    kept, used, rows, shown = [], 0, 0, set()
    for block in blocks:
        extra = (len(separator) if kept else 0) + len(block.text)
        if used + extra <= allowance:
            kept.append(block.text); used += extra; rows += block.rows; shown.update(block.paths)
            continue
        lines, partial = block.text.split("\n"), []
        base = used + (len(separator) if kept else 0)
        for line in lines:
            add = len(line) + (1 if partial else 0)
            if base + sum(len(x) for x in partial) + len(partial) - (1 if partial else 0) + add > allowance:
                break
            partial.append(line)
        if partial:
            kept.append("\n".join(partial))
        break
    return separator.join(kept), rows, frozenset(shown)


def resume_key(paths, shown):
    last = None
    for path in sorted(paths):
        if path not in shown:
            return last
        last = path
    return last


paths = [f"/data/dir{i // 100:03}/file{i:05}.md" for i in range(10_000)]
result = Rows[EntryRow](ops=("ls",), rows=tuple(EntryRow(path=Path(p), kind="file") for p in paths), next_after=Path(paths[-1]))
body = result.to_str().split("\n\n")[0]
blocks = [Block(line, 1, (line,)) for line in body.split("\n")]
budget = 32_768
marker_max = len(f"[output truncated: {len(body)} characters removed, {len(blocks)} rows remaining; set limit, or list a subdirectory]")
more_max = len("more: after=") + max(len(p) for p in paths)
allowance = budget - (len("\n") + marker_max) - (len("\n\n") + more_max)
kept, rows, shown = cut(blocks, "\n", allowance)
key = resume_key(paths, shown)
marker = f"[output truncated: {len(body) - len(kept)} characters removed, {len(blocks) - rows} rows remaining; set limit, or list a subdirectory]"
text = f"{kept}\n{marker}\n\nmore: after={key}"
print("ls 10k: body", len(body), "kept rows", rows, "text", len(text), "<= budget", len(text) <= budget, "key", key)

tree = Rows[EntryRow](ops=("tree",), rows=(EntryRow(path=Path("/t/a"), kind="directory"), EntryRow(path=Path("/t/a/b.md"), kind="file"), EntryRow(path=Path("/t/a-c.md"), kind="file")))
print(repr(tree.to_str()), "key order", sorted(["/t/a", "/t/a/b.md", "/t/a-c.md"]))
print("tree resume after drawing t, a, b.md:", resume_key(["/t", "/t/a", "/t/a/b.md", "/t/a-c.md"], frozenset({"/t", "/t/a", "/t/a/b.md"})))
