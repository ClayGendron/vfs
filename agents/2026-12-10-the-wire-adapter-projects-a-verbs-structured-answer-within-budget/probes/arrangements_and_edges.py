"""Probe rendering edge cases across all arrangements at dev 4cfbc4a."""

from __future__ import annotations

import json

from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Grant, Grants, Graph, Maintenance, Outcome, Ranking, Rows


def probe_edges() -> None:
    # 1. Single read of empty text file
    empty_read = Rows[EntryRow](ops=("read",), rows=(EntryRow(path=Path("/empty.txt"), kind="file", content=""),))
    print("1. single empty read to_str:", repr(empty_read.to_str(budget=32_768)))
    print("   payload:", empty_read.to_payload())

    # 2. Single read of multiline file cut mid-block at budget=80
    multi_lines = "\n".join(f"line {i:03d} some text here" for i in range(50))
    long_read = Rows[EntryRow](ops=("read",), rows=(EntryRow(path=Path("/doc.txt"), kind="file", content=multi_lines),))
    print("2. single multiline read @ budget=120:\n  ", repr(long_read.to_str(budget=120)))

    # 3. Two-file read cut mid-second-file
    two_read = Rows[EntryRow](
        ops=("read",),
        rows=(
            EntryRow(path=Path("/a.txt"), kind="file", content="short\n"),
            EntryRow(path=Path("/b.txt"), kind="file", content=multi_lines),
        ),
    )
    print("3. two-file read @ budget=150:\n  ", repr(two_read.to_str(budget=150)))

    # 4. Duplicate paths in ls (e.g. version 1 and version 2)
    dup_ls = Rows[EntryRow](
        ops=("ls",),
        rows=(
            EntryRow(path=Path("/x.txt"), kind="file", version=1),
            EntryRow(path=Path("/x.txt"), kind="file", version=2),
        ),
    )
    print("4. duplicate paths ls:\n  ", repr(dup_ls.to_str(budget=32_768)))

    # 5. Grep with projection=('content',) and one row with no lines
    grep_mixed = Rows[GrepHit](
        ops=("grep",),
        rows=(
            GrepHit(path=Path("/a.txt"), lines=(GrepLine(number=1, start=1, end=1, content="hit"),)),
            GrepHit(path=Path("/b.txt"), lines=()),
        ),
    )
    print("5. grep projection=('content',):", repr(grep_mixed.to_str(projection=("content",), budget=32_768)))
    print("   grep default:", repr(grep_mixed.to_str(budget=32_768)))

    # 6. Write: 1 file + 1 directory
    write_mixed = Rows[Change](
        ops=("write",),
        rows=(
            Change(path=Path("/dir"), kind="directory", status="created"),
            Change(path=Path("/dir/a.txt"), kind="file", status="created", version=1),
        ),
    )
    print("6. write 1 file + 1 dir:\n  ", repr(write_mixed.to_str(budget=32_768)))

    # 7. Write with fatal error + 1 succeeded file
    write_partial = Rows[Change](
        ops=("write",),
        rows=(Change(path=Path("/ok.txt"), kind="file", status="created", version=1),),
        errors=[classified(ErrorKind.permission_denied, Path("/nope.txt"))],
    )
    print("7. write partial failure:\n  ", repr(write_partial.to_str(budget=32_768)))

    # 8. Partial failure on ls (5 rows + 1 fatal error)
    ls_partial = Rows[EntryRow](
        ops=("ls",),
        rows=tuple(EntryRow(path=Path(f"/f{i}.txt"), kind="file") for i in range(5)),
        errors=[classified(ErrorKind.permission_denied, Path("/secret"))],
    )
    print("8. ls partial failure:\n  ", repr(ls_partial.to_str(budget=32_768)))

    # 9. Graph with disconnected edge (edge whose source is not in graph.nodes)
    g_disc = Graph(
        ops=("traverse",),
        nodes=(Node(path=Path("/a.txt"), depth=0),),
        edges=(
            EdgeRow(source=Path("/a.txt"), type="cites", target=Path("/b.txt")),
            EdgeRow(source=Path("/ghost.txt"), type="cites", target=Path("/a.txt")),
        ),
    )
    print("9. graph with edge from non-node:\n  ", repr(g_disc.to_str(budget=32_768)))

    # 10. Graph with duplicate-path nodes or multiple edges between same pair
    g_multi = Graph(
        ops=("traverse",),
        nodes=(
            Node(path=Path("/a.txt"), depth=0),
            Node(path=Path("/b.txt"), depth=1),
        ),
        edges=(
            EdgeRow(source=Path("/a.txt"), type="cites", target=Path("/b.txt")),
            EdgeRow(source=Path("/a.txt"), type="imports", target=Path("/b.txt")),
        ),
    )
    print("10. graph with two edges a->b:\n  ", repr(g_multi.to_str(budget=32_768)))

    # 11. Grants: failed grants vs empty grants vs populated grants
    g_fail = Grants(ops=("grants",), grants=(), errors=[classified(ErrorKind.permission_denied, Path("/x"))])
    print("11. failed grants:", repr(g_fail.to_str(budget=32_768)))
    print("    failed grants payload:", g_fail.to_payload())

    # 12. Measure minimum compact JSON envelope size for max-length path (4096 bytes)
    max_path = "/" + "a" * 4095
    min_env = {
        "success": True,
        "ops": ["ls"],
        "rows": [],
        "next_after": max_path,
        "errors": [
            json.loads(
                classified(
                    ErrorKind.truncated,
                    severity=Severity.warning,
                    detail="scope with paths, add ext or globs, or set max_count",
                    data={"vfs.elided": {"rows": 10_000, "first": max_path, "extras": 100}},
                ).model_dump_json(exclude_none=True)
            )
        ],
    }
    min_env_bytes = len(json.dumps(min_env, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    print(f"12. minimum compact JSON envelope with two 4096-byte paths: {min_env_bytes:,}B")


if __name__ == "__main__":
    probe_edges()
