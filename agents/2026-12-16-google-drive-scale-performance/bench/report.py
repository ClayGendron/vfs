"""``results.md``, written from the result files and the diff between their commits, and from nothing else.

The page leads with what a person reads: the runs, each major finding of the code review with the
count that catches it, the shape checks, and the complexity ledger. Then, for each head against the
one below on each engine, the regressions and improvements counted by front and count with the
largest regressions; and the time of one warm call of each verb on four networks. The full list of
verdicts stays with ``python -m bench.runner compare``.
"""

from __future__ import annotations

import collections
import itertools
import re
from dataclasses import dataclass
from typing import Any

from .gate import (
    LADDER_VERBS,
    RULES,
    SHAPES,
    STATISTICS_COUNT,
    Verdict,
    adds_up,
    check_shapes,
    compare,
    gated_value,
    ladder_name,
    rung_label,
    snapshot_warning,
)
from .ledger import commit_order, ledger
from .network import PROFILES, modelled_ms


@dataclass(frozen=True)
class Finding:
    """One major finding of the review, and where the harness looks for it.

    ``check`` is a workload compared with the head below, or a shape check judged against the head
    below when ``shape`` is set. A finding no workload can see names the reason in ``unseen``. ``note``
    says why a check that is not red falls short; it is printed only then, and it may type no figure:
    each value it cites is a ``{below|head:workload:count}`` read from the result files.
    """

    label: str
    head: str
    engine: str
    check: str = ""
    count: str = ""
    shape: bool = False
    unseen: str = ""
    note: str = ""


_G10, _G1000 = rung_label(10), rung_label(1_000)
_PAGE = "vector_page_write_4096x1536"
FINDINGS: tuple[Finding, ...] = (
    Finding(
        "Ranked search scans every chunk past 8 grant ranges",
        "1bc11eba",
        "postgres",
        ladder_name("search_vector", _G10, "warm"),
        "blocks",
    ),
    Finding(
        "Ranked search scans every chunk past 8 grant ranges",
        "1bc11eba",
        "postgres",
        "ladder_search_vector_10_vs_1",
        "engine_work",
        shape=True,
    ),
    Finding(
        "Ranked search past 8 grant ranges spills its sort to disk",
        "1bc11eba",
        "postgres",
        f"search_vector_spills_nothing_{_G10}",
        "temp_blocks_written",
        shape=True,
    ),
    *(
        Finding("The term interner's hash collides on chosen tokens", "1bc11eba", e, "hostile_tokens", "best_ms", True)
        for e in ("sqlite", "postgres")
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
        note=(
            "the review measured it on a corpus far larger than scale `small`, where the call reads "
            f"{{head:{ladder_name('ls', _G1000, 'warm')}:blocks}} blocks"
        ),
    ),
    *(
        Finding(
            "The grant list travels with every statement",
            "1bc11eba",
            e,
            ladder_name("glob", _G1000, "warm"),
            "bytes_sent",
        )
        for e in ("postgres", "sqlite")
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
    Finding("A page of vectors is one statement", "1bc11eba", "postgres", _PAGE, "temp_blocks_written"),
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
        note=(
            "the scan is older than the change and reads {below:search_lexical_only_gdrive_1000:blocks} blocks "
            "below; the parallel plan it lost shows only in a clock"
        ),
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
        note=(
            "the head below has no skip scan and walks the directory too, in "
            "{below:shapes_ls_page_wide_member:vm_steps} steps; a skip scan that never skips costs as much"
        ),
    ),
    Finding(
        "The SQLite owner skip scan does not skip", "39e0e731", "sqlite", "wide_ls_member", "engine_work", shape=True
    ),
    *(
        Finding("meet is a nested loop over the recursion", "fc2cb009", e, "graph_meet_4_seeds_cluster_large", count)
        for e, count in (("postgres", "blocks"), ("sqlite", "vm_steps"))
    ),
    *(
        Finding("meet is a nested loop over the recursion", "fc2cb009", e, "meet_graph_size", "engine_work", True)
        for e in ("postgres", "sqlite")
    ),
    Finding(
        "SQLite builds the whole recursion before the limit applies",
        "fc2cb009",
        "sqlite",
        "graph_neighborhood_d6_l10_cluster",
        "vm_steps",
    ),
    Finding(
        "SQLite builds the whole recursion before the limit applies",
        "fc2cb009",
        "sqlite",
        "neighborhood_graph_size",
        "engine_work",
        shape=True,
    ),
    Finding(
        "A small limit ships everything", "fc2cb009", "postgres", "graph_neighborhood_d6_l10_cluster", "bytes_received"
    ),
    Finding("A small limit ships everything", "fc2cb009", "postgres", "hub_neighborhood", "bytes_received", shape=True),
    Finding(
        "A small limit ships everything", "fc2cb009", "postgres", "neighborhood_graph_size", "bytes_received", True
    ),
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
"""The review's major findings, each with the workload or shape check that should catch it."""

NETWORK_WORKLOADS = (
    *(ladder_name(verb, _G1000, "warm") for verb in LADDER_VERBS),
    "write_single_overwrite_gdrive_1000",
    "write_batch_1000_system",
    "index_refresh_200_files",
    "group_grant_then_20_members",
)
"""One warm call of each verb; the findings' own workloads are added to the network tables."""
LARGEST = 15
"""The largest regressions listed for each pair of heads; ``compare`` lists them all."""

_NOTE_VALUE = re.compile(r"\{(below|head):([a-z0-9_]+):([a-z_]+)\}")
_GENERATED = (
    "Generated by `python -m bench.runner report` from the result files under `results/` and the diff "
    "between their commits; edit those, never this file."
)
_FINDINGS_NOTE = (
    "For a workload, *below* and *head* are the count on the head below and on the head that carries the "
    "finding, and the verdict is the gate's rule; a count that adds up is the call's total, foreground and "
    "background. For a shape check (marked *shape*), both values are the ratio on each head, and the verdict "
    "is the shape check against the head below: *red* when the head made it red, *red, also red below* when "
    "the cost was already there."
)
_SHAPES_NOTE = (
    "Each cell is the measured ratio (or value) and its verdict against the head below; the first head on "
    "each engine has no baseline, so a value past its bound reads *red* there and fails nothing. Only checks "
    "that are not a pass on some file are listed; a check absent everywhere else is left out."
)
_LEDGER_NOTE = (
    "What each commit added to the code against the one below, computed from the diff: lines under `src/` "
    "and `crates/`, schema tables and indexes net added, module-level numeric constants added or changed, "
    "and test pins whose equality became a bound in the same hunk."
)
_NETWORK_NOTE = (
    "Each profile column is the total: the median of the local timed pass plus the modelled network time, "
    "with the network's share in brackets. The model is arithmetic on the counted pass: the round-trip time "
    "times round trips, ramp round trips and two TLS round trips per connection opened, plus bytes each way "
    "at the profile's bandwidth. The profiles are an assumption, typical of public clouds."
)


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------


def build_report(results: list[dict[str, Any]]) -> str:
    """The whole of ``results.md`` for *results*, heads oldest first within each engine."""
    by_engine: dict[str, list[dict[str, Any]]] = {}
    for result in sorted(results, key=_order):
        by_engine.setdefault(result["meta"]["engine"], []).append(result)
    lines = _header(results)
    lines += _findings(by_engine)
    lines += _shapes(by_engine)
    lines += _ledger(results)
    lines += comparisons(by_engine)
    lines += _network(by_engine.get("postgres", []))
    return "\n".join(lines).rstrip() + "\n"


def finding_row(f: Finding, below: dict[str, Any], head: dict[str, Any]) -> str:
    """One row of the findings table: the check, its value on each head, and the verdict."""
    if f.shape:
        verdict = next(v for v in check_shapes(head, below) if (v.workload, v.count) == (f.check, f.count))
        word = _shape_word(verdict)
        values = (_shown(verdict.base), _shown(verdict.current))
        name = f"`{f.check}` (shape)"
    else:
        found = {(v.workload, v.count): v for v in compare(below, head)}
        rule = next((r for r in RULES if r.count == f.count), None)
        skipped = found.get((f.check, STATISTICS_COUNT)) if rule is not None and adds_up(rule) else None
        v = found.get((f.check, f.count)) or found.get((f.check, "status")) or skipped
        word = _rule_word(v)
        values = (_count(below, f.check, f.count), _count(head, f.check, f.count))
        name = f"`{f.check}`"
    if f.note and word.startswith("not red"):
        word += f": {fill_note(f.note, below, head)}"
    return _row(f.label, f"`{f.head}`", f.engine, name, f.count, *values, word)


def fill_note(note: str, below: dict[str, Any], head: dict[str, Any]) -> str:
    """*note* with each ``{below|head:workload:count}`` replaced by that count; a typed figure is refused."""
    if not _NOTE_VALUE.search(note):
        raise ValueError(f"the note cites no value from the result files: {note!r}")
    if re.search(r"\d", _NOTE_VALUE.sub("", note)):
        raise ValueError(f"the note types a figure instead of citing it: {note!r}")
    files = {"below": below, "head": head}
    return _NOTE_VALUE.sub(lambda m: str(_count(files[m.group(1)], m.group(2), m.group(3))), note)


def comparisons(by_engine: dict[str, list[dict[str, Any]]]) -> list[str]:
    """The section that reads each head against the one below, per engine."""
    lines = [
        "## Each head against the one below",
        "",
        "Regressions and improvements counted by front and count, then the largest regressions by ratio; "
        "`python -m bench.runner compare` lists every verdict.",
        "",
    ]
    for engine, results in by_engine.items():
        for below, head in itertools.pairwise(results):
            verdicts = compare(below, head)
            fronts = {w["name"]: w.get("front", "") for w in head["workloads"]}
            lines += [f"### {engine}: `{_head(head)}` against `{_head(below)}`", ""]
            if warning := snapshot_warning(below, head):
                lines += [f"{warning.capitalize()}.", ""]
            lines += _tally(verdicts, fronts)
            if passes := sorted(v.workload for v in verdicts if v.count == STATISTICS_COUNT):
                noun = "workload" if len(passes) == 1 else "workloads"
                named = ", ".join(f"`{name}`" for name in passes)
                lines += [
                    "",
                    f"Statistics passes differ on {len(passes)} {noun}, whose additive counts are not gated: {named}.",
                ]
            worst = sorted((v for v in verdicts if v.kind == "regression"), key=lambda v: (-(v.ratio or 0), v.workload))
            lines += ["", "```", *(_verdict_line(v) for v in worst[:LARGEST]), "```", ""] if worst else [""]
    return lines


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _order(result: dict[str, Any]) -> tuple[str, int]:
    return result["meta"]["engine"], commit_order(_commit(result))


def _commit(result: dict[str, Any]) -> str:
    return str(result["meta"].get("vfs_code_commit") or result["meta"]["vfs_commit"])


def _head(result: dict[str, Any]) -> str:
    return _commit(result)[:8]


def _header(results: list[dict[str, Any]]) -> list[str]:
    meta = results[0]["meta"]
    ordered = sorted(results, key=_order)
    engines = sorted({f"{r['meta']['engine']} {r['meta']['engine_version']}" for r in results})
    vectors = sorted({f"{r['meta']['engine']} vector {r['meta']['vector_version']}" for r in results})
    heads = ", ".join(dict.fromkeys(f"`{_head(r)}` (schema {r['meta']['schema_version']})" for r in ordered))
    lines = [
        f"# Scale benchmark results: the wire and the work, on {len({_head(r) for r in results})} heads "
        f"and {len({r['meta']['engine'] for r in results})} engines",
        "",
        _GENERATED,
        "",
        f"Heads: {heads}. Engines: {'; '.join(engines)}; {'; '.join(vectors)}. Scale `{meta['scale']}`, "
        f"Linux kernel tree at `{meta['kernel_commit'][:12]}`, harness version {meta['harness_version']}. "
        f"Machine: {meta['cpus']} cores, {meta['memory_bytes'] / 2**30:.1f} GiB, Python {meta['python']}.",
        "",
        "| Head | Engine | Snapshot | Workloads | ok | slow | error | evicted | Run seconds |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in ordered:
        statuses = [w["status"] for w in r["workloads"]]
        evicted = sum(1 for w in r["workloads"] if w.get("evicted"))
        seconds = round(sum(r["meta"].get("front_seconds", {}).values()))
        counted = [statuses.count(s) for s in ("ok", "slow", "error")]
        snapshot = f"`{r['meta'].get('snapshot_id', '')[:8]}`"
        lines.append(_row(f"`{_head(r)}`", r["meta"]["engine"], snapshot, len(statuses), *counted, evicted, seconds))
    stopped: dict[tuple[str, str, str], list[str]] = collections.defaultdict(list)
    for r in ordered:
        for w in r["workloads"]:
            if w["status"] != "ok":
                why = f"{w['status']} {w.get('error', '')}".strip()
                stopped[(_head(r), r["meta"]["engine"], why)].append(w["name"])
    if stopped:
        lines += ["", "Workloads not `ok`, grouped by what stopped them:", ""]
        for (head, engine, why), names in stopped.items():
            shown = ", ".join(f"`{n}`" for n in names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
            lines.append(f"- `{head}` {engine}, {why}: {shown}")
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
            lines.append(_row(f.label, f"`{f.head}`", f.engine, "none", "none", "", "", f"not caught: {f.unseen}"))
            continue
        pair = _pair(by_engine.get(f.engine, []), f.head)
        if pair is None:
            lines.append(_row(f.label, f"`{f.head}`", f.engine, f"`{f.check}`", f.count, "", "", "not run"))
            continue
        lines.append(finding_row(f, *pair))
    return [*lines, ""]


def _shapes(by_engine: dict[str, list[dict[str, Any]]]) -> list[str]:
    columns: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = []
    for engine, results in by_engine.items():
        columns += [(engine, r, results[i - 1] if i else None) for i, r in enumerate(results)]
    verdicts = [{(v.workload, v.count): v for v in check_shapes(r, below)} for _, r, below in columns]
    header = " | ".join(f"{engine} `{_head(r)}`" for engine, r, _ in columns)
    lines = [
        "## Shape checks",
        "",
        _SHAPES_NOTE,
        "",
        f"| Check | Count | Bound | {header} |",
        "|---|---|---|" + "---|" * len(columns),
    ]
    passing = 0
    for shape in SHAPES:
        cells = [found.get((shape.name, shape.count)) for found in verdicts]
        if all(v is None or v.kind in ("pass", "absent") for v in cells):
            passing += 1
            continue
        shown = [_shape_cell(v) for v in cells]
        lines.append(f"| `{shape.name}` | {shape.count} | {shape.bound} | {' | '.join(shown)} |")
    return [*lines, "", f"{passing} other shape checks pass, or do not apply, on every file.", ""]


def _ledger(results: list[dict[str, Any]]) -> list[str]:
    commits = sorted({_commit(r) for r in results}, key=commit_order)
    lines = [
        "## Complexity ledger",
        "",
        _LEDGER_NOTE,
        "",
        "| Commit | Against | src + / - | crates + / - | Tables | Indexes | Constants | Loosened pins |",
        "|---|---|---|---|---|---|---|---|",
    ]
    details: list[str] = []
    for base, head in itertools.pairwise(commits):
        found = ledger(base, head)
        n = found.lines
        lines.append(
            _row(
                f"`{head[:8]}`",
                f"`{base[:8]}`",
                f"{n['src_added']} / {n['src_removed']}",
                f"{n['crates_added']} / {n['crates_removed']}",
                found.schema["tables"],
                found.schema["indexes"],
                len(found.constants),
                len(found.loosened),
            )
        )
        details += [f"- `{head[:8]}` {i.change}: `{i.path}:{i.line}` `{i.text}`" for i in found.constants]
        details += [f"- `{head[:8]}` loosened pin: `{i.path}:{i.line}` `{i.text}`" for i in found.loosened]
    return [*lines, "", *details, ""]


def _tally(verdicts: list[Verdict], fronts: dict[str, str]) -> list[str]:
    cells: dict[tuple[str, str], list[int]] = collections.defaultdict(lambda: [0, 0])
    for v in verdicts:
        if v.kind in ("regression", "improvement"):
            cells[(fronts.get(v.workload, "?"), v.count)][v.kind == "improvement"] += 1
    if not cells:
        return ["No count moved past its rule."]
    counts = sorted({count for _, count in cells})
    rows = [
        _row(f"`{front}`", *(_pair_cell(cells.get((front, c))) for c in counts))
        for front in sorted({front for front, _ in cells})
    ]
    return [
        "Each cell is regressions / improvements.",
        "",
        "| Front | " + " | ".join(counts) + " |",
        "|---|" + "---|" * len(counts),
        *rows,
    ]


def _network(results: list[dict[str, Any]]) -> list[str]:
    lines = ["## Time on four networks (PostgreSQL)", "", _NETWORK_NOTE, ""]
    wanted = list(dict.fromkeys([*NETWORK_WORKLOADS, *(f.check for f in FINDINGS if f.check and not f.shape)]))
    names = list(PROFILES)
    for r in results:
        found = {w["name"]: w for w in r["workloads"]}
        lines += [
            f"### `{_head(r)}`",
            "",
            "| Workload | Local ms | " + " | ".join(f"{n} ms" for n in names) + " |",
            "|---|---|" + "---|" * len(names),
        ]
        for name in wanted:
            w = found.get(name)
            if w is None or w["status"] != "ok":
                lines.append(f"| `{name}` | {w['status'] if w else 'absent'} |" + " |" * len(names))
                continue
            local = w["ms"]["median"]
            totals = []
            for n in names:
                network = modelled_ms(PROFILES[n], w["counts"])
                totals.append(f"{local + network:,.1f} ({network / (local + network):.0%})")
            lines.append(f"| `{name}` | {local:,.1f} | {' | '.join(totals)} |")
        lines.append("")
    return lines


def _row(*cells: Any) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _pair(results: list[dict[str, Any]], head: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for below, current in itertools.pairwise(results):
        if _head(current).startswith(head[:8]):
            return below, current
    return None


def _count(result: dict[str, Any], name: str, count: str) -> Any:
    workload = next((w for w in result["workloads"] if w["name"] == name), None)
    if workload is None:
        return "absent"
    if workload["status"] != "ok":
        return workload["status"]
    rule = next((r for r in RULES if r.count == count), None)
    return gated_value(workload, rule) if rule is not None else workload["counts"].get(count)


def _rule_word(v: Verdict | None) -> str:
    if v is None:
        return "not red"
    word = {
        "regression": "red",
        "accepted": "accepted",
        "improvement": "not red, an improvement",
        "different_snapshot": "different snapshot",
        "absent": "absent",
        "skipped": "skipped: statistics passes differ"
        if v.count == STATISTICS_COUNT
        else "skipped: engine counts evicted",
    }[v.kind]
    return f"{word} ({v.base} to {v.current})" if v.count == "status" else word


def _shape_word(v: Verdict) -> str:
    return {
        "regression": "red",
        "standing": "red, also red below",
        "accepted": "accepted",
        "improvement": "not red, an improvement",
        "pass": "not red",
        "not_comparable": "not comparable: the rows differ",
        "absent": "absent",
    }.get(v.kind, v.kind)


def _shape_cell(v: Verdict | None) -> str:
    if v is None or v.current is None:
        return v.kind.replace("_", " ") if v is not None else "absent"
    word = {"regression": " red", "standing": " standing", "red": " red", "accepted": " accepted"}.get(v.kind, "")
    return f"{_shown(v.current)}{word}"


def _pair_cell(cell: list[int] | None) -> str:
    return f"{cell[0]} / {cell[1]}" if cell else ""


def _verdict_line(v: Verdict) -> str:
    ratio = "inf" if v.ratio == float("inf") else f"{v.ratio:.2f}x" if v.ratio is not None else ""
    return f"{v.workload:<48} {v.count:<24} {v.base} -> {v.current} {ratio}".rstrip()


def _shown(value: Any) -> str:
    if isinstance(value, float):
        return "inf" if value == float("inf") else f"{value:.2f}"
    return "" if value is None else str(value)
