"""A model of decisions 4 to 6, 13 and 18 as amended, run over dev's rendered text to fix every budget the tests name.

The blocks of the path list, the table, the tree and a line's output are built from the text dev draws today;
the cut, the reservation, the rule that a cut must shorten the text, and resume_key follow the spec.
"""
from typing import NamedTuple

from vfs.models import EntryRow
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Rows, Run


class Block(NamedTuple):
    text: str
    rows: int
    paths: tuple[str, ...]


class Cut(NamedTuple):
    text: str
    characters_removed: int
    rows_remaining: int
    shown: frozenset[str]


def cut_body(blocks, separator, allowance):
    full = separator.join(b.text for b in blocks)
    kept, used, rows, shown = [], 0, 0, set()
    total_rows = sum(b.rows for b in blocks)
    for block in blocks:
        sep = len(separator) if kept else 0
        if used + sep + len(block.text) <= allowance:
            kept.append(block.text); used += sep + len(block.text); rows += block.rows; shown.update(block.paths)
            continue
        lines = block_lines(block.text)
        if len(lines) > 1:
            prefix = []
            for line in lines[:-1]:
                candidate = "\n".join([*prefix, line])
                if used + sep + len(candidate) > allowance:
                    break
                prefix.append(line)
            if prefix:
                kept.append("\n".join(prefix))
        break
    text = separator.join(kept)
    return Cut(text, len(full) - len(text), total_rows - rows, frozenset(shown))


def block_lines(text):
    """The lines of a block: a final newline ends the last line and starts no empty one."""
    pieces = text.split("\n")
    return pieces[:-1] if text.endswith("\n") else pieces


def joined_marker(kept, mark):
    """The marker begins a line of its own: one newline after a kept body that does not end in one."""
    if not kept:
        return mark
    return kept + mark if kept.endswith("\n") else f"{kept}\n{mark}"


def plural(word, n):
    return f"1 {word}" if n == 1 else f"{n} {word}s"


def marker(n, r, hint):
    tail = f"; {hint}" if hint else ""
    return f"[output truncated: {plural('character', n)} removed, {plural('row', r)} remaining{tail}]"


def resume_key(paths, shown):
    last = None
    for p in sorted(paths):
        if p not in shown:
            return last
        last = p
    return last


def rows_text(blocks, separator, *, note="", errors="", next_after=None, budget=None, hint=None):
    """The text of a Rows, Graph or Grants body under decisions 4, 6 and 13."""
    body = separator.join(b.text for b in blocks)
    more = "" if next_after is None else f"more: after={next_after}"
    whole = "\n\n".join(p for p in (body, note, more, errors) if p)
    if budget is None or len(whole) <= budget:
        return whole, None
    drawn = [p for b in blocks for p in b.paths]
    rows = sum(b.rows for b in blocks)
    more_reserve = "" if next_after is None else "more: after=" + "x" * max([len(next_after), *map(len, drawn)])
    reserve = 1 + len(marker(len(body), rows, hint)) + sum(2 + len(p) for p in (note, more_reserve, errors) if p)
    cut = cut_body(blocks, separator, max(0, budget - reserve))
    if next_after is None:
        more = ""
    elif cut.rows_remaining:
        key = resume_key(drawn, cut.shown)
        more = "" if key is None else f"more: after={key}"
    head = joined_marker(cut.text, marker(cut.characters_removed, cut.rows_remaining, hint))
    text = "\n\n".join(p for p in (head, note, more, errors) if p)
    return (text, cut) if len(text) < len(whole) else (whole, None)


def output_blocks(output):
    pieces = output.split("\n")
    blocks = [Block(p + "\n", 1, ()) for p in pieces[:-1]]
    if pieces[-1]:
        blocks.append(Block(pieces[-1], 1, ()))
    return blocks


def run_text(output, facts, *, budget=None, hint=None):
    """The text of a Run under decisions 4, 6 and 18."""
    whole = f"{output}\n{facts}" if facts else output
    if budget is None or len(whole) <= budget:
        return whole, None
    blocks = output_blocks(output)
    reserve = len(marker(len(output), len(blocks), hint)) + 1 + (1 + len(facts) if facts else 0)
    cut = cut_body(blocks, "", max(0, budget - reserve))
    text = joined_marker(cut.text, marker(cut.characters_removed, cut.rows_remaining, hint)) + "\n" + (f"\n{facts}" if facts else "")
    return (text, cut) if len(text) < len(whole) else (whole, None)


def path_blocks(paths):
    return [Block(p, 1, (p,)) for p in sorted(paths)]


def tree_blocks(rows):
    """Blocks of dev's tree text: a line finishes a row when a row has the path its indentation names."""
    answer = Rows[EntryRow](ops=("tree",), rows=tuple(rows))
    have = {str(r.path) for r in rows}
    blocks, stack = [], []
    for line in answer.to_str().split("\n"):
        name = line.split("── ", 1)[1].rstrip("/")
        depth = (len(line.split("── ", 1)[0]) - 1) // 4
        stack = [*stack[:depth], name]
        path = "/" + "/".join(stack)
        blocks.append(Block(line, 1, (path,)) if path in have else Block(line, 0, ()))
    return blocks


LS_HINT = "set limit, or list a subdirectory"
LINE_HINT = "narrow the command or redirect it to a file"


def least_budget(fn, want):
    """The least budget at which fn(budget) satisfies want, scanning upward."""
    for budget in range(1, 200_000):
        if want(fn(budget)):
            return budget
    return None


def main() -> None:
    # H1 worked examples.
    paths = [f"/docs/file-{i:02}.md" for i in range(20)]
    text, cut = rows_text(path_blocks(paths), "\n", budget=200, hint=LS_HINT)
    print("H1 rows example:", repr(text), len(text))
    out = "".join(f"line {i}\n" for i in range(1, 31))
    text, cut = run_text(out, "", budget=150, hint=LINE_HINT)
    print("H1 run example:", repr(text), len(text))

    # M1: cuts that would lengthen the text are not made.
    print("M1 delete /a, 9:", rows_text([Block("Deleted /a", 1, ())], "\n", budget=9)[1])
    warnings = "\n".join(f"WARNING /w{i}: Not found — Check the path with ls or glob, or create the entry first. (retry: never)" for i in range(20))
    print("M1 empty ls, 50:", rows_text([Block("(no entries)", 0, ())], "\n", errors=warnings, budget=50, hint=LS_HINT)[1])
    fact = "WARNING /x: Not found — Check the path with ls or glob, or create the entry first. (retry: never)"
    print("M1 empty run, 5:", run_text("", fact, budget=5, hint=LINE_HINT)[1])

    # M2 tree: /t/a, /t/a/b.md, /t/a-c00.md .. /t/a-c99.md with a key.
    rows = [EntryRow(path=Path("/t/a"), kind="directory"), EntryRow(path=Path("/t/a/b.md"), kind="file")]
    rows += [EntryRow(path=Path(f"/t/a-c{i:02}.md"), kind="file") for i in range(100)]
    blocks = tree_blocks(rows)
    print("tree first lines:", [b.text for b in blocks[:4]])
    key = "/t/a/b.md"
    def tree_at(budget):
        return rows_text(blocks, "\n", next_after=key, budget=budget, hint="set limit or max_depth")
    def keeps_three(result):
        cut = result[1]
        return cut is not None and cut.text.count("\n") == 2
    lo = least_budget(tree_at, keeps_three)
    hi = least_budget(tree_at, lambda r: r[1] is not None and r[1].text.count("\n") >= 3)
    print("tree keeps exactly t, a/, b.md for budgets", lo, "to", hi - 1, "; at", lo, ":", repr(tree_at(lo)[0][-80:]))

    # M2 run: 200 lines of x and a last line 'end' with no newline, exec, budget 300.
    out = "x\n" * 200 + "end"
    text, cut = run_text(out, "", budget=300)
    print("run end: R", cut.rows_remaining, "N", cut.characters_removed, "len", len(text), "kept lines", cut.text.count("\n"))
    print("cut_body a/b:", cut_body([Block("a\n", 1, ()), Block("b", 1, ())], "", 2))

    # Next-after nodes over a 2,000-row ls page of /big/f0000.md ...
    page = [f"/big/f{i:04}.md" for i in range(2000)]
    def ls_at(budget, key=page[-1]):
        return rows_text(path_blocks(page), "\n", next_after=key, budget=budget, hint=LS_HINT)
    b100 = least_budget(ls_at, lambda r: r[1] is not None and len(r[1].shown) == 100)
    print("ls page keeps 100 rows from budget", b100, ":", ls_at(b100)[0].split("\n")[-3:])
    b_none = least_budget(lambda b: ls_at(b, None), lambda r: r[1] is not None and len(r[1].shown) == 100)
    print("ls no key keeps 100 rows from budget", b_none, ":", ls_at(b_none, None)[0].split("\n")[-2:])
    print("ls page budget 120:", repr(ls_at(120)[0]), len(ls_at(120)[0].split("\n")))

    # Marker layout: 200 rows, table of path and mime_type with mime unpopulated, one warning, a key.
    tbl = Rows[EntryRow](ops=("ls",), rows=tuple(EntryRow(path=Path(p), kind="file") for p in page[:200]),
                         next_after=Path(page[199]))
    whole = tbl.to_str(projection=("path", "mime_type"))
    body, note = whole.split("\n\n")[0], whole.split("\n\n")[1]
    lines = body.split("\n")
    tblocks = [Block("\n".join(lines[:2]), 0, ())] + [Block(l, 1, (p,)) for l, p in zip(lines[2:], page[:200])]
    text, cut = rows_text(tblocks, "\n", note=note, errors=fact, next_after=page[199], budget=1000, hint=LS_HINT)
    print("layout, budget 1000:", len(text), cut.rows_remaining, repr(text[-420:]))

    # Read of 5,000 lines under 2,000.
    content = "".join(f"line {i:04}\n" for i in range(5000))
    text, cut = rows_text([Block(content, 1, ())], "\n", budget=2000, hint="set range")
    print("read 5000:", len(text), cut.rows_remaining, cut.characters_removed == len(content) - len(cut.text))

    # Tail larger than the budget: 500 rows, 20 errors, a note, budget 50.
    errs = "\n".join(f"ERROR /e{i}: boom" for i in range(20))
    text, cut = rows_text(path_blocks(page[:500]), "\n", note="NOTE: mime_type not populated for any observations.",
                          errors=errs, budget=50, hint=LS_HINT)
    print("tail > budget:", cut is not None, repr(text[:120]))

    # Envelope unchanged: 500 rows under 64.
    print("500 rows, 64:", rows_text(path_blocks(page[:500]), "\n", budget=64, hint=LS_HINT)[1] is not None)

    # Action with a 300-character path under 200.
    long = "/" + "p" * 299
    text, cut = rows_text([Block(f"Deleted {long}", 1, ())], "\n", budget=200)
    print("action 300:", repr(text), cut.rows_remaining)

    # Hint fixtures: a 100-row body of lines of at least 10 characters under 400, no tail.
    hundred = [f"/h/row{i:03}.md" for i in range(100)]
    for hint in (LS_HINT, "scope with paths, add ext or globs, or set max_count"):
        text, cut = rows_text(path_blocks(hundred), "\n", budget=400, hint=hint)
        print("hint fixture:", len(text), cut is not None and cut.rows_remaining > 0, text.endswith(hint + "]"))
    print("largest reservation with no tail, 100 rows, body < 10**5:",
          1 + len(marker(99_999, 100, "scope with paths, add ext or globs, or set max_count")))

    # The shell line and the Run of 1,000 numbered lines under 500.
    out = "".join(f"line {i}\n" for i in range(1, 1001)) + "cat: /nope: No such file or directory\n"
    fact = "WARNING /nope: Not found — Check the path with ls or glob, or create the entry first. (retry: never)"
    text, cut = run_text(out, fact, budget=500, hint=LINE_HINT)
    print("line 500:", len(text), cut.rows_remaining, repr(text[-250:]))


main()


def fixed_budgets() -> None:
    """The budgets the tests name, each checked to give the stated count."""
    page = [f"/big/f{i:04}.md" for i in range(2000)]
    for budget, key in ((1530, page[-1]), (1505, None)):
        text, cut = rows_text(path_blocks(page), "\n", next_after=key, budget=budget, hint=LS_HINT)
        print("ls", budget, key is not None, len(text) <= budget, len(cut.shown), text.split("\n")[-1])
    text, cut = rows_text(path_blocks(page), "\n", next_after=page[-1], budget=120, hint=LS_HINT)
    print("ls 120:", len(cut.shown), "more:" in text)


fixed_budgets()
