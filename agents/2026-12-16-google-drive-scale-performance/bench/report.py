"""``results.md``, written from the result files and the complexity ledger, and from nothing else.

The report compares each head with the one below it on each engine, runs the shape checks on each
file, prints what each head added to the code, and turns each PostgreSQL workload's wire counts
into time on the four network profiles. Its first table lists each major finding of the code
review with the workload and the count that catch it, both values, and the verdict.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any

from .gate import RULES, SHAPES, Verdict, check_shapes, compare, gated_value, ladder_name, rung_label
from .ledger import HEADS, KINDS, diff_counts, items_of
from .network import PROFILES, modelled_ms


@dataclass(frozen=True)
class Finding:
    """One major finding of the review, and where the harness looks for it.

    ``check`` is a workload compared with the head below, or a shape check of the head's own file when
    ``shape`` is set. A finding no workload can see names the reason in ``unseen`` instead. ``note``
    says why a check that is not red falls short, and is printed only then.
    """

    label: str
    head: str
    engine: str
    check: str = ""
    count: str = ""
    shape: bool = False
    unseen: str = ""
    note: str = ""


_G1000 = rung_label(1_000)
_G9 = ladder_name("search_vector", rung_label(9), "warm")
_SMALL = "scale `small` holds 38,478"
FINDINGS: tuple[Finding, ...] = (
    Finding("Ranked search scans every chunk past 8 grant ranges", "1bc11eba", "postgres", _G9, "blocks"),
    Finding(
        "Ranked search scans every chunk past 8 grant ranges",
        "1bc11eba",
        "postgres",
        "search_9_vs_8_grants",
        "engine_work",
        shape=True,
    ),
    Finding(
        "Ranked search past 8 grant ranges spills its sort to disk", "1bc11eba", "postgres", _G9, "temp_blocks_written"
    ),
    *(
        Finding(
            "The term interner's hash collides on chosen tokens",
            "1bc11eba",
            engine,
            "hostile_tokens",
            "best_ms",
            shape=True,
            note=(
                "the check is declared at 2 files, where indexing a 2 MiB file costs seconds on every head; "
                "the 4-file refreshes' clocks in the result files show the growth"
            ),
        )
        for engine in ("sqlite", "postgres")
    ),
    Finding("A new connection costs more round trips", "1bc11eba", "postgres", "fresh_stat", "round_trips"),
    Finding(
        "Planner settings outlive a transaction behind a pooler",
        "1bc11eba",
        "postgres",
        unseen="a pooler and a second client are outside the harness; the spec leaves it to a test with the fix",
    ),
    Finding(
        "The visible-set statement picks the wrong index",
        "1bc11eba",
        "postgres",
        ladder_name("ls", _G1000, "warm"),
        "blocks",
        note=f"the review measured it at 800,000 entries; {_SMALL}",
    ),
    Finding(
        "The grant list travels with every statement",
        "1bc11eba",
        "postgres",
        ladder_name("glob", _G1000, "warm"),
        "bytes_sent",
    ),
    Finding(
        "The grant list travels with every statement",
        "1bc11eba",
        "sqlite",
        ladder_name("glob", _G1000, "warm"),
        "bytes_sent",
    ),
    Finding(
        "The grant list travels with every statement",
        "1bc11eba",
        "postgres",
        "ladder_glob_10000_vs_1000",
        "bytes_sent",
        shape=True,
    ),
    Finding(
        "A glob with a literal prefix walks every child on SQLite",
        "1bc11eba",
        "sqlite",
        "shapes_glob_prefix_wide",
        "vm_steps",
    ),
    Finding(
        "A glob with a literal prefix walks every child on SQLite",
        "1bc11eba",
        "sqlite",
        "wide_glob_prefix",
        "engine_work",
        shape=True,
    ),
    Finding(
        "A page of vectors is one statement",
        "1bc11eba",
        "postgres",
        "vector_page_write_4096x1536",
        "largest_flight_sent",
        note="the driver's executemany on the head below pipelines the page as one flight too",
    ),
    Finding(
        "A page of vectors is one statement",
        "1bc11eba",
        "postgres",
        "vector_page_write_4096x1536",
        "temp_blocks_written",
    ),
    Finding(
        "The rights cache counts entries and bytes fill first",
        "1bc11eba",
        "postgres",
        unseen="the cost is resident memory across many callers of 1,000 grants; the harness counts no memory",
    ),
    Finding(
        "The lexical statistics read scans every document row",
        "1bc11eba",
        "postgres",
        "search_lexical_only_gdrive_1000",
        "blocks",
        note="the scan is older than the change; the parallel plan it lost shows only in a clock",
    ),
    Finding(
        "The stale-row sweep deletes current rows",
        "39e0e731",
        "postgres",
        unseen="a correctness defect after a rebuild; out of the harness's scope, pinned by a test with the fix",
    ),
    Finding(
        "Production code detects whether a test replaced a function",
        "39e0e731",
        "postgres",
        unseen="a defect of the code's shape, not of a cost; out of scope",
    ),
    Finding(
        "On SQLite the background writer starves callers",
        "39e0e731",
        "sqlite",
        unseen="contention is a clock under concurrency; the spec leaves it to the review's scripts and a counted test",
    ),
    Finding(
        "A grant to a group rewrites every member's rows",
        "39e0e731",
        "postgres",
        "group_grant_then_20_members",
        "wal_bytes",
    ),
    Finding(
        "A grant to a group rewrites every member's rows",
        "39e0e731",
        "sqlite",
        "group_grant_then_20_members",
        "vm_steps",
    ),
    Finding(
        "The queue holds whole resolutions and drops errors silently",
        "39e0e731",
        "postgres",
        unseen="memory held and errors swallowed; the harness counts neither",
    ),
    Finding(
        "The SQLite owner skip scan does not skip",
        "39e0e731",
        "sqlite",
        "shapes_ls_page_wide_member",
        "vm_steps",
        note="the head below has no skip scan and walks the directory too; a skip scan that never skips costs as much",
    ),
    Finding(
        "The SQLite owner skip scan does not skip", "39e0e731", "sqlite", "wide_ls_member", "engine_work", shape=True
    ),
    Finding("meet is a nested loop over the recursion", "fc2cb009", "postgres", "graph_meet_8_seeds", "blocks"),
    Finding("meet is a nested loop over the recursion", "fc2cb009", "sqlite", "graph_meet_8_seeds", "vm_steps"),
    Finding(
        "meet is a nested loop over the recursion",
        "fc2cb009",
        "postgres",
        "meet_seeds",
        "engine_work",
        shape=True,
        note="8 seeds cost what 4 do in a cluster of 500 nodes; the review's 36 s meet ran on 2,000 nodes of 50 edges",
    ),
    Finding(
        "SQLite builds the whole recursion before the limit applies",
        "fc2cb009",
        "sqlite",
        "graph_neighborhood_d6_l10_cluster",
        "vm_steps",
    ),
    Finding(
        "A small limit ships everything", "fc2cb009", "postgres", "graph_neighborhood_d6_l10_cluster", "bytes_received"
    ),
    Finding("A small limit ships everything", "fc2cb009", "postgres", "hub_neighborhood", "bytes_received", shape=True),
    Finding(
        "The overflow marker is the last row",
        "fc2cb009",
        "postgres",
        "graph_neighborhood_d2_l128_cluster",
        "bytes_received",
    ),
    Finding(
        "Deduplication on entry and depth expands a node once per depth",
        "fc2cb009",
        "postgres",
        "graph_neighborhood_d6_l128_cluster",
        "blocks",
    ),
    Finding(
        "The per-row rights check became an assert",
        "fc2cb009",
        "postgres",
        unseen="only `python -O` removes the check; no answer differed, so no count can move",
    ),
)


_GENERATED = (
    "Generated by `python -m bench.runner report` from the result files under `results/` and the "
    "complexity ledger; edit those, never this file."
)
_FINDINGS_NOTE = (
    "For a workload, *below* and *head* are the count on the head below and on the head that carries the "
    "finding, and the verdict is the gate's rule; a count that adds up is the call's total, foreground and "
    "background. For a shape check (marked *shape*), both values are the ratio on each head, and the verdict "
    "is the bound's. A finding no workload can see says why."
)
_SHAPES_NOTE = (
    "Each cell is the ratio of the count between the two workloads of one file (or the value, for a check "
    "of one workload) and `red` when it passes the bound. A check needs no baseline, so a red on `dev` is "
    "a cost `dev` already had."
)
_LEDGER_NOTE = (
    "What each head added to the code, beside what it saved. Lines and schema objects come from the diff; "
    "the other items are the hand-kept list in `bench/ledger.py`, each checked by a test to still stand "
    "at its line."
)
_NETWORK_NOTE = (
    "Local is the median of the timed pass on this machine. Each profile is arithmetic on the counted "
    "pass: the round-trip time times round trips, ramp round trips and two TLS round trips per connection "
    "opened, plus bytes each way at the profile's bandwidth. The profiles are an assumption, typical of "
    "public clouds."
)


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------


def build_report(results: list[dict[str, Any]]) -> str:
    """The whole of ``results.md`` for *results*, heads in the ledger's order within each engine."""
    by_engine: dict[str, list[dict[str, Any]]] = {}
    for result in sorted(results, key=_order):
        by_engine.setdefault(result["meta"]["engine"], []).append(result)
    lines = _header(results)
    lines += _findings(by_engine)
    lines += _comparisons(by_engine)
    lines += _shapes(by_engine)
    lines += _ledger(by_engine)
    lines += _network(by_engine.get("postgres", []))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _order(result: dict[str, Any]) -> tuple[str, int]:
    return result["meta"]["engine"], _rank(_head(result))


def _head(result: dict[str, Any]) -> str:
    return str(result["meta"].get("vfs_code_commit") or result["meta"]["vfs_commit"])[:8]


def _rank(head: str) -> int:
    return next((i for i, h in enumerate(HEADS) if head.startswith(h) or h.startswith(head)), len(HEADS))


def _header(results: list[dict[str, Any]]) -> list[str]:
    meta = results[0]["meta"]
    engines = sorted({f"{r['meta']['engine']} {r['meta']['engine_version']}" for r in results})
    vectors = sorted({f"{r['meta']['engine']} vector {r['meta']['vector_version']}" for r in results})
    heads = ", ".join(
        dict.fromkeys(f"`{_head(r)}` (schema {r['meta']['schema_version']})" for r in sorted(results, key=_order))
    )
    lines = [
        "# Scale benchmark results: the wire and the work, on four heads and two engines",
        "",
        _GENERATED,
        "",
        f"Heads: {heads}. Engines: {'; '.join(engines)}; {'; '.join(vectors)}. Scale `{meta['scale']}`, "
        f"Linux kernel tree at `{meta['kernel_commit'][:12]}`, harness version {meta['harness_version']}. "
        f"Machine: {meta['cpus']} cores, {meta['memory_bytes'] / 2**30:.1f} GiB, Python {meta['python']}.",
        "",
        "| Head | Engine | Workloads | ok | slow | error | Run seconds |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in sorted(results, key=_order):
        statuses = [w["status"] for w in r["workloads"]]
        seconds = round(sum(r["meta"].get("front_seconds", {}).values()))
        counted = [statuses.count(s) for s in ("ok", "slow", "error")]
        lines.append(_row(f"`{_head(r)}`", r["meta"]["engine"], len(statuses), *counted, seconds))
    slow = [(r, w) for r in results for w in r["workloads"] if w["status"] != "ok"]
    if slow:
        lines += ["", "Workloads not `ok`, with the deadline or the error that stopped them:", ""]
        lines += [
            f"- `{_head(r)}` {r['meta']['engine']} `{w['name']}`: {w['status']} {w.get('error', '')}".rstrip()
            for r, w in sorted(slow, key=lambda rw: (_order(rw[0]), rw[1]["name"]))
        ]
    return [*lines, ""]


def _findings(by_engine: dict[str, list[dict[str, Any]]]) -> list[str]:
    lines = [
        "## The review's major findings and the counts that catch them",
        "",
        _FINDINGS_NOTE,
        "",
        "| Finding | Head | Engine | Workload or shape | Count | Below | Head | Verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for f in FINDINGS:
        if f.unseen:
            lines.append(f"| {f.label} | `{f.head}` | {f.engine} | none | none | | | not caught: {f.unseen} |")
            continue
        pair = _pair(by_engine.get(f.engine, []), f.head)
        if pair is None:
            lines.append(f"| {f.label} | `{f.head}` | {f.engine} | `{f.check}` | {f.count} | | | not run |")
            continue
        below, head = pair
        if f.shape:
            b, h = _shape_verdict(below, f.check, f.count), _shape_verdict(head, f.check, f.count)
            verdict = _word(h.kind, f.note) if h is not None else "absent"
            name = f"`{f.check}` (shape)"
            lines.append(_row(f.label, f"`{f.head}`", f.engine, name, f.count, _ratio_of(b), _ratio_of(h), verdict))
            continue
        verdicts = {(v.workload, v.count): v for v in compare(below, head)}
        found = verdicts.get((f.check, f.count)) or verdicts.get((f.check, "status"))
        before, after = _count(below, f.check, f.count), _count(head, f.check, f.count)
        verdict = _word(found.kind, f.note) if found is not None else f"not red: {f.note or 'within its rule'}"
        if found is not None and found.count == "status":
            verdict += f" ({found.base} to {found.current})"
        lines.append(
            f"| {f.label} | `{f.head}` | {f.engine} | `{f.check}` | {f.count} | {before} | {after} | {verdict} |"
        )
    return [*lines, ""]


def _comparisons(by_engine: dict[str, list[dict[str, Any]]]) -> list[str]:
    lines = [
        "## Each head against the one below",
        "",
        "Every count that moved past its rule, regressions in full; improvements are counted, and listed by "
        "`python -m bench.runner compare`.",
        "",
    ]
    for engine, results in by_engine.items():
        for below, head in itertools.pairwise(results):
            verdicts = compare(below, head)
            kinds = [v.kind for v in verdicts]
            lines += [
                f"### {engine}: `{_head(head)}` against `{_head(below)}`",
                "",
                f"{kinds.count('regression')} regressions, {kinds.count('accepted')} accepted, "
                f"{kinds.count('improvement')} improvements, {kinds.count('absent')} absent.",
                "",
                "```",
                *_lines(verdicts, ("regression", "accepted", "absent")),
                "```",
                "",
            ]
    return lines


def _shapes(by_engine: dict[str, list[dict[str, Any]]]) -> list[str]:
    columns = [(engine, r) for engine, results in by_engine.items() for r in results]
    header = " | ".join(f"{engine} `{_head(r)}`" for engine, r in columns)
    lines = [
        "## Shape checks",
        "",
        _SHAPES_NOTE,
        "",
        f"| Check | Count | Bound | {header} |",
        "|---|---|---|" + "---|" * len(columns),
    ]
    by_file = [{(v.workload, v.count): v for v in check_shapes(r)} for _, r in columns]
    for shape in SHAPES:
        cells = []
        for verdicts in by_file:
            v = verdicts.get((shape.name, shape.count))
            cells.append(
                "absent"
                if v is None or v.kind == "absent"
                else f"{_ratio_of(v)}{' red' if v.kind == 'regression' else ''}"
            )
        lines.append(f"| `{shape.name}` | {shape.count} | {shape.bound} | {' | '.join(cells)} |")
    return [*lines, ""]


def _ledger(by_engine: dict[str, list[dict[str, Any]]]) -> list[str]:
    heads = sorted({_head(r) for results in by_engine.values() for r in results}, key=_rank)
    lines = [
        "## Complexity ledger",
        "",
        _LEDGER_NOTE,
        "",
        "| Head | src + / - | crates + / - | Tables | Indexes | "
        + " | ".join(f"{k.capitalize()} items" for k in KINDS)
        + " |",
        "|---|---|---|---|---|" + "---|" * len(KINDS),
    ]
    details: list[str] = []
    for below, head in itertools.pairwise(heads):
        counts = diff_counts(below, head)
        items = items_of(head)
        tally = " | ".join(str(sum(1 for i in items if i.kind == k)) for k in KINDS)
        src = f"{counts['src_added']} / {counts['src_removed']}"
        crates = f"{counts['crates_added']} / {counts['crates_removed']}"
        lines.append(_row(f"`{head}`", src, crates, counts["tables"], counts["indexes"], tally))
        details += [f"- `{head}` {i.kind}: `{i.path}:{i.line}`, {i.note}." for i in items]
    return [*lines, "", *details, ""]


def _network(results: list[dict[str, Any]]) -> list[str]:
    lines = [
        "## Time on four networks (PostgreSQL)",
        "",
        _NETWORK_NOTE,
        "",
    ]
    names = list(PROFILES)
    for r in results:
        lines += [
            f"### `{_head(r)}`",
            "",
            "| Workload | Local ms | " + " | ".join(f"{n} ms" for n in names) + " |",
            "|---|---|" + "---|" * len(names),
        ]
        for w in r["workloads"]:
            if w["status"] != "ok":
                lines.append(f"| `{w['name']}` | {w['status']} |" + " |" * len(names))
                continue
            modelled = " | ".join(f"{modelled_ms(PROFILES[n], w['counts']):.1f}" for n in names)
            lines.append(f"| `{w['name']}` | {w['ms']['median']:.1f} | {modelled} |")
        lines.append("")
    return lines


def _row(*cells: Any) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _pair(results: list[dict[str, Any]], head: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for below, current in itertools.pairwise(results):
        if _head(current).startswith(head[:8]):
            return below, current
    return None


def _shape_verdict(result: dict[str, Any], name: str, count: str) -> Verdict | None:
    return next((v for v in check_shapes(result) if (v.workload, v.count) == (name, count)), None)


def _ratio_of(verdict: Verdict | None) -> str:
    if verdict is None or verdict.kind == "absent":
        return "absent"
    if verdict.base is None:
        return str(verdict.current)
    ratio = verdict.current / verdict.base if verdict.base else float("inf") if verdict.current else 1.0
    return f"{ratio:.2f}"


def _count(result: dict[str, Any], name: str, count: str) -> Any:
    workload = next((w for w in result["workloads"] if w["name"] == name), None)
    if workload is None:
        return "absent"
    if workload["status"] != "ok":
        return workload["status"]
    rule = next((r for r in RULES if r.count == count), None)
    return gated_value(workload, rule) if rule is not None else workload["counts"].get(count)


def _word(kind: str, note: str = "") -> str:
    if kind == "regression":
        return "red"
    if kind == "accepted":
        return "accepted"
    why = f": {note}" if note else ""
    if kind == "improvement":
        return f"not red, an improvement{why}"
    return f"not red{why or ': within its bound'}"


def _lines(verdicts: list[Verdict], kinds: tuple[str, ...]) -> list[str]:
    from_gate = [v for v in verdicts if v.kind in kinds]
    return [
        f"{v.kind:<11} {v.workload:<48} {v.count:<28} {v.base} -> {v.current}"
        + (f" ({v.ratio:.2f}x)" if v.ratio not in (None, float("inf")) else "")
        for v in sorted(from_gate, key=lambda v: (v.workload, v.count))
    ] or ["none"]
