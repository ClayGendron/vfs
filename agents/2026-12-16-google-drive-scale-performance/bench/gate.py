"""The gate: which result files may be compared, which change in a count is a regression, and the shape checks.

Two kinds of check. A rule compares one count of a workload between a baseline and a current file
(``RULES``). A shape check needs no baseline: it is the ratio of one count between two workloads of
the same file that differ only in something the cost should not follow (``SHAPES``). Both answer
the same question, whether a call costs in proportion to what it returns and never to the corpus.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any, Literal

from .accepted import ACCEPTED, Accepted

HARNESS_VERSION = 4
"""Bumped whenever a workload or a count changes meaning; files of two versions are never compared."""

MATCH_KEYS = ("kernel_commit", "scale", "engine", "harness_version")
"""Metadata two result files must share before their counts mean the same thing."""

RuleKind = Literal["increase", "relative", "from_zero", "difference"]
VerdictKind = Literal[
    "regression",
    "standing",
    "red",
    "improvement",
    "accepted",
    "absent",
    "skipped",
    "different_snapshot",
    "not_comparable",
    "pass",
]


class RefusedError(Exception):
    """Two result files measured different things, so no count of one can be read against the other."""


@dataclass(frozen=True)
class Rule:
    """When one count regresses: a rise past a floor, a relative rise past one, any rise from zero, or any change."""

    count: str
    kind: RuleKind
    ratio: float = 0.0
    floor: float = 0.0


RULES: tuple[Rule, ...] = (
    Rule("round_trips", "increase"),
    Rule("statements", "increase"),
    Rule("connections", "increase"),
    Rule("ramp_round_trips", "increase", floor=1),
    Rule("bytes_sent", "relative", 0.10, 1_024),
    Rule("bytes_received", "relative", 0.10, 1_024),
    Rule("largest_flight_sent", "relative", 0.10, 1_024),
    Rule("largest_flight_received", "relative", 0.10, 1_024),
    Rule("blocks", "relative", 0.25, 200),
    Rule("vm_steps", "relative", 0.25, 2_000),
    Rule("wal_bytes", "relative", 0.25, 16_384),
    Rule("temp_blocks_written", "from_zero"),
    Rule("rows", "difference"),
    Rule("fingerprint", "difference"),
)
ADDITIVE_KINDS = ("increase", "relative")
"""Rules of counts that add up; they compare the call's total, foreground plus background.

The split between the two is by time, so a background task that starts during the call lands on either
side from run to run; the total does not move.
"""
ENGINE_COUNTS = frozenset({"blocks", "temp_blocks_written", "wal_bytes", "engine_rows", "engine_calls"})
"""Counts read from ``pg_stat_statements``, so PostgreSQL's alone; an evicted statement voids them all."""
INDEX_VERBS = ("search", "grep")
"""Workloads whose plan follows the snapshot's index and statistics, so two snapshots may differ."""
STATISTICS_COUNT = "additive counts"
"""The count named by the one verdict printed when two records' planner-statistics passes differ."""
UNMEASURED = "a count this engine does not measure"
"""The reason of an absent shape check whose count the file's engine never measures."""
SHAPE_WORSE = 0.25
"""A shape check past its bound on both files fails only when the current ratio is this much worse."""

# ---------------------------------------------------------------------------
# Names the shape checks and the workloads share
# ---------------------------------------------------------------------------

LADDER_VERBS = ("stat", "read", "ls", "glob", "grep", "search_vector", "search_lexical", "traverse")
RUNGS = (1, 10, 100, 1_000, 10_000)
"""Direct grants held by each caller of the ladder, tenfold apart; a group of 20 holding 1,000 is the last rung."""
GROUP_RUNG = "group1000"
SCATTER_RUNG = "scatter5000"
"""A caller of 5,000 single-file grants, no two adjacent in path order, so no two of its spans merge."""


def rung_label(grants: int) -> str:
    """The label of the ladder caller holding *grants* direct grants."""
    return f"g{grants:05d}"


def ladder_name(verb: str, rung: str, mode: Literal["cold", "warm"]) -> str:
    """The workload of one read verb by one rung of the ladder, cold or warm."""
    return f"ladder_{verb}_{rung}_{mode}"


AFTER_CHANGES = ("overwrite_1000", "move_1000")
"""The day's changes a search is measured after, each beside the same search after none (``"0"``)."""
AFTER_SEARCHES = ("lexical", "vector", "hybrid")
AFTER_RUNGS = (1, 1_000)
"""The rungs that search after the writes; their grants lie on the ladder, outside every file written."""
AFTER_PASSES = (1, 32)
"""Partial passes run before a search, each over a few files no ladder caller sees, each its own delta epoch."""


def passes_change(passes: int) -> str:
    """The change of the front that runs *passes* partial passes before its searches."""
    return f"passes_{passes}"


def after_name(change: str, search: str, rung: str) -> str:
    """The workload of one search by one rung after one day's change, or after none."""
    return f"aftersearch_{change}_{search}_{rung}"


@dataclass(frozen=True)
class Shape:
    """The product of one count over ``top`` divided by its product over ``bottom``, at most ``bound``.

    With no ``bottom`` the check bounds one value. With ``same_rows`` the workloads are compared only
    when each returned the same number of rows, since a larger answer may cost more.
    """

    name: str
    top: tuple[str, ...]
    bottom: tuple[str, ...]
    count: str
    bound: float
    same_rows: bool = False


SHAPES: tuple[Shape, ...] = (
    Shape("wide_glob_prefix", ("shapes_glob_prefix_wide",), ("shapes_glob_prefix_narrow",), "engine_work", 3),
    Shape("wide_ls_member", ("shapes_ls_page_wide_member",), ("shapes_ls_page_narrow_member",), "engine_work", 3),
    *(
        Shape("hub_neighborhood", ("graph_neighborhood_d2_l10_hub",), ("graph_neighborhood_d2_l10_star",), count, 3)
        for count in ("bytes_received", "engine_work")
    ),
    *(
        Shape(name, (f"{small}_large",), (small,), count, 3, same_rows=True)
        for name, small in (
            ("meet_graph_size", "graph_meet_4_seeds_cluster"),
            ("neighborhood_graph_size", "graph_neighborhood_d6_l10_cluster"),
        )
        for count in ("engine_work", "bytes_received")
    ),
    *(
        Shape(
            f"ladder_{verb}_{high}_vs_{low}",
            (ladder_name(verb, rung_label(high), "warm"),),
            (ladder_name(verb, rung_label(low), "warm"),),
            count,
            2,
            same_rows=True,
        )
        for verb in LADDER_VERBS
        for low, high in itertools.pairwise(RUNGS)
        for count in ("bytes_sent", "engine_work")
    ),
    *(
        Shape(f"{verb}_spills_nothing_{rung}", (ladder_name(verb, rung, "warm"),), (), "temp_blocks_written", 0)
        for verb in ("search_vector", "search_lexical")
        for rung in (*(rung_label(n) for n in RUNGS), GROUP_RUNG, SCATTER_RUNG)
    ),
    # A search's cost follows its answer, not the files written beside it since the last rebuild.
    *(
        Shape(
            f"{after_name(change, search, rung_label(n))}_vs_0",
            (after_name(change, search, rung_label(n)),),
            (after_name("0", search, rung_label(n)),),
            "engine_work",
            1.5,
        )
        for change in AFTER_CHANGES
        for search in AFTER_SEARCHES
        for n in AFTER_RUNGS
    ),
    # Nor does it follow how many delta epochs stand beside the base since the last rebuild.
    *(
        Shape(
            f"{after_name(passes_change(many), search, rung_label(n))}_vs_{passes_change(few)}",
            (after_name(passes_change(many), search, rung_label(n)),),
            (after_name(passes_change(few), search, rung_label(n)),),
            "engine_work",
            1.5,
        )
        for few, many in (AFTER_PASSES,)
        for search in AFTER_SEARCHES
        for n in AFTER_RUNGS
    ),
    # Linear work doubles when its input doubles; the control's doubling cancels the machine.
    Shape(
        "hostile_tokens",
        ("hostile_refresh_4", "control_refresh_2"),
        ("hostile_refresh_2", "control_refresh_4"),
        "best_ms",
        1.5,
    ),
)


@dataclass(frozen=True)
class Verdict:
    """The outcome of one rule or shape check on one workload and count.

    For a rule, ``base`` and ``current`` are the count in each file; for a shape check they are the
    measured ratio in the baseline (``None`` without one) and in the current file.
    """

    workload: str
    count: str
    base: Any
    current: Any
    kind: VerdictKind
    reason: str = ""

    @property
    def ratio(self) -> float | None:
        """Current over base, where both are numbers."""
        if not isinstance(self.base, (int, float)) or not isinstance(self.current, (int, float)):
            return None
        if self.base == 0:
            return None if self.current == 0 else float("inf")
        return self.current / self.base


# ---------------------------------------------------------------------------
# Comparability
# ---------------------------------------------------------------------------


def check_comparable(baseline: dict[str, Any], current: dict[str, Any]) -> None:
    """Raise :class:`RefusedError` naming each metadata field on which the two files differ."""
    base, cur = baseline["meta"], current["meta"]
    differing = [key for key in MATCH_KEYS if base.get(key) != cur.get(key)]
    if differing:
        detail = ", ".join(f"{key}: {base.get(key)!r} against {cur.get(key)!r}" for key in differing)
        raise RefusedError(f"the files measured different things ({detail})")


def snapshot_warning(baseline: dict[str, Any], current: dict[str, Any]) -> str:
    """One line when the two files measured different snapshots of the corpus, else an empty string."""
    if baseline["meta"].get("snapshot_id") == current["meta"].get("snapshot_id"):
        return ""
    return (
        "warning: the two files measured different snapshots (another schema or another build), so a search "
        "or grep may follow another index or other statistics; their blocks and steps are marked, not gated"
    )


# ---------------------------------------------------------------------------
# Rules and shape checks
# ---------------------------------------------------------------------------


def compare(
    baseline: dict[str, Any],
    current: dict[str, Any],
    accepted: tuple[Accepted, ...] = ACCEPTED,
    *,
    only_common: bool = False,
) -> list[Verdict]:
    """Every count that moved past its rule between the two files; unchanged counts are left out.

    With *only_common*, a workload absent from either file is left out rather than reported.
    """
    check_comparable(baseline, current)
    other_snapshot = bool(snapshot_warning(baseline, current))
    now = {w["name"]: w for w in current["workloads"]}
    verdicts: list[Verdict] = []
    for base in baseline["workloads"]:
        name = base["name"]
        cur = now.get(name)
        if cur is None and only_common:
            continue
        if cur is None or base["status"] != "ok" or cur["status"] != "ok":
            verdicts.extend(_status(name, base, cur))
            continue
        evicted = base.get("evicted") or cur.get("evicted")
        if evicted:
            reason = "a statement was evicted from pg_stat_statements during the call"
            verdicts.append(Verdict(name, "engine counts", None, None, "skipped", reason))
        passes = base.get("statistics_statements", 0), cur.get("statistics_statements", 0)
        if passes[0] != passes[1]:
            reason = f"statistics passes differ: {passes[0]} against {passes[1]} statements"
            verdicts.append(Verdict(name, STATISTICS_COUNT, None, None, "skipped", reason))
        for rule in RULES:
            if evicted and rule.count in ENGINE_COUNTS:
                continue
            if passes[0] != passes[1] and adds_up(rule):
                continue
            before, after = gated_value(base, rule), gated_value(cur, rule)
            if before is None or after is None:
                continue
            if _regressed(rule, before, after):
                if other_snapshot and rule.count in ("blocks", "vm_steps") and _index_dependent(name):
                    verdicts.append(Verdict(name, rule.count, before, after, "different_snapshot"))
                else:
                    verdicts.append(_judged(Verdict(name, rule.count, before, after, "regression"), accepted, after))
            elif _improved(rule, before, after):
                verdicts.append(Verdict(name, rule.count, before, after, "improvement"))
    return verdicts


def check_shapes(
    result: dict[str, Any], baseline: dict[str, Any] | None = None, accepted: tuple[Accepted, ...] = ACCEPTED
) -> list[Verdict]:
    """Every shape check on one file, judged against the same check on *baseline* when given.

    Against a baseline, a check past its bound is a regression when the baseline was within it, or
    when both are past it and the current ratio is more than ``SHAPE_WORSE`` worse; otherwise it is
    standing, a cost the baseline already had. Without a baseline, or when the baseline could not
    measure the check, a check past its bound is ``red``, which is printed and fails nothing.
    """
    verdicts: list[Verdict] = []
    for shape in SHAPES:
        measured, why = _measure(result, shape)
        if measured is None:
            unmeasured = shape.count in ENGINE_COUNTS and result["meta"].get("engine") == "sqlite"
            reason = UNMEASURED if unmeasured else ""
            verdicts.append(Verdict(shape.name, shape.count, None, None, why or "absent", reason))
            continue
        base = _measure(baseline, shape)[0]
        past = measured > shape.bound
        if base is None:
            kind: VerdictKind = "red" if past else "pass"
        elif not past:
            kind = "improvement" if base > shape.bound else "pass"
        elif base <= shape.bound or measured > base * (1 + SHAPE_WORSE):
            kind = "regression"
        else:
            kind = "standing"
        reason = f"{_shown(measured)} against at most {shape.bound}"
        verdict = Verdict(shape.name, shape.count, base, measured, kind, reason)
        verdicts.append(_judged(verdict, accepted, measured) if kind == "regression" else verdict)
    return verdicts


def adds_up(rule: Rule) -> bool:
    """Whether *rule* reads a count that adds up over the call, which a statistics pass more or less moves."""
    return rule.kind in ADDITIVE_KINDS or rule.count in ENGINE_COUNTS


def gated_value(workload: dict[str, Any], rule: Rule) -> Any:
    """The value a rule reads: the call's total for an additive count, the foreground value otherwise."""
    value = _value(workload, rule.count)
    if value is None or rule.kind not in ADDITIVE_KINDS:
        return value
    return value + workload.get("background", {}).get(rule.count, 0)


def failed(verdicts: list[Verdict]) -> bool:
    """Whether any verdict is an unaccepted regression."""
    return any(v.kind == "regression" for v in verdicts)


RENDER_ORDER = (
    "regression",
    "accepted",
    "standing",
    "red",
    "different_snapshot",
    "skipped",
    "not_comparable",
    "absent",
    "improvement",
)


def render(verdicts: list[Verdict]) -> str:
    """One line per verdict that is not a pass, grouped by kind, failures first and improvements last."""
    order = {kind: i for i, kind in enumerate(RENDER_ORDER)}
    lines = []
    for v in sorted((v for v in verdicts if v.kind != "pass"), key=lambda v: (order[v.kind], v.workload, v.count)):
        ratio = f" ({v.ratio:.2f}x)" if v.ratio is not None and v.ratio != float("inf") else ""
        reason = f"  {v.reason}" if v.reason else ""
        kind = v.kind.replace("_", " ")
        lines.append(
            f"{kind:<18} {v.workload:<48} {v.count:<24} {_shown(v.base)} -> {_shown(v.current)}{ratio}{reason}"
        )
    return "\n".join(lines)


def render_run_shapes(verdicts: list[Verdict]) -> str:
    """:func:`render` of a run's own shape checks, with the checks it could not compute as one count line."""
    left_out = sum(1 for v in verdicts if v.kind == "absent" and v.reason != UNMEASURED)
    unmeasured = sum(1 for v in verdicts if v.kind == "absent" and v.reason == UNMEASURED)
    lines = [render([v for v in verdicts if v.kind != "absent"]) or "every shape check it could compute passed"]
    if left_out:
        lines.append(f"{left_out} shape checks need workloads this run left out or that errored")
    if unmeasured:
        lines.append(f"{unmeasured} shape checks read {UNMEASURED}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _value(workload: dict[str, Any], count: str) -> Any:
    counts = workload.get("counts", {})
    if count == "engine_work":
        return counts["blocks"] if counts.get("blocks") is not None else counts.get("vm_steps")
    if count == "best_ms":
        return workload.get("ms", {}).get("min")
    if count == "fingerprint":
        return workload.get("fingerprint")
    return counts.get(count)


def _regressed(rule: Rule, base: Any, cur: Any) -> bool:
    if rule.kind == "difference":
        return cur != base
    if rule.kind == "increase":
        return cur - base > rule.floor
    if rule.kind == "from_zero":
        return base == 0 and cur > 0
    return cur > base * (1 + rule.ratio) and cur - base > rule.floor


def _improved(rule: Rule, base: Any, cur: Any) -> bool:
    if rule.kind in ("difference", "from_zero"):
        return False
    if rule.kind == "increase":
        return base - cur > rule.floor
    return base > cur * (1 + rule.ratio) and base - cur > rule.floor


def _status(name: str, base: dict[str, Any], cur: dict[str, Any] | None) -> list[Verdict]:
    if cur is None:
        return [Verdict(name, "status", base["status"], None, "absent", "not run on the current head")]
    if base["status"] == cur["status"]:
        return []
    if base["status"] == "ok":
        return [Verdict(name, "status", "ok", cur["status"], "regression", cur.get("error", ""))]
    return [Verdict(name, "status", base["status"], cur["status"], "improvement")]


def _judged(verdict: Verdict, accepted: tuple[Accepted, ...], value: float) -> Verdict:
    for entry in accepted:
        if (entry.workload, entry.count) == (verdict.workload, verdict.count) and value <= entry.up_to:
            return Verdict(verdict.workload, verdict.count, verdict.base, verdict.current, "accepted", entry.reason)
    return verdict


def _measure(result: dict[str, Any] | None, shape: Shape) -> tuple[float | None, VerdictKind | None]:
    """The check's value on *result*, or ``None`` with the reason: a workload absent or not comparable."""
    if result is None or (shape.count in ENGINE_COUNTS and result["meta"].get("engine") == "sqlite"):
        return None, "absent"
    found = {w["name"]: w for w in result["workloads"]}
    named = [found.get(name) for name in (*shape.top, *shape.bottom)]
    if any(w is None or w["status"] == "error" for w in named):
        return None, "absent"
    present = [w for w in named if w is not None]
    if any(w["status"] == "slow" for w in present):
        return float("inf"), None
    if shape.same_rows and len({w["counts"].get("rows") for w in present}) > 1:
        return None, "not_comparable"
    values = [_value(w, shape.count) if not (w.get("evicted") and _engine(shape.count)) else None for w in present]
    numbers = [float(v) for v in values if v is not None]
    if len(numbers) < len(values):
        return None, "absent"
    top = math.prod(numbers[: len(shape.top)])
    bottom = math.prod(numbers[len(shape.top) :])
    if bottom == 0:
        return (1.0 if top == 0 else float("inf")), None
    return top / bottom, None


def _engine(count: str) -> bool:
    return count == "engine_work" or count in ENGINE_COUNTS


def _index_dependent(name: str) -> bool:
    return any(verb in name for verb in INDEX_VERBS)


def _shown(value: Any) -> str:
    if isinstance(value, float):
        return "inf" if value == float("inf") else f"{value:.2f}"
    return str(value)
