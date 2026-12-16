"""The gate: which result files may be compared, which change in a count is a regression, and the shape checks.

Two kinds of check. A rule compares one count of a workload between a baseline and a current file
(``RULES``). A shape check needs no baseline: it is the ratio of one count between two workloads of
the same file that differ only in something the cost should not follow (``SHAPES``). Both answer
the same question, whether a call costs in proportion to what it returns and never to the corpus.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from .accepted import ACCEPTED, Accepted

HARNESS_VERSION = 2
"""Bumped whenever a workload or a count changes meaning; files of two versions are never compared."""

MATCH_KEYS = ("kernel_commit", "scale", "engine", "harness_version")
"""Metadata two result files must share before their counts mean the same thing."""

RuleKind = Literal["increase", "relative", "from_zero", "difference"]
VerdictKind = Literal["regression", "improvement", "accepted", "absent", "pass"]


class RefusedError(Exception):
    """Two result files measured different things, so no count of one can be read against the other."""


@dataclass(frozen=True)
class Rule:
    """When one count regresses: any rise, a relative rise past a floor, any rise from zero, or any change."""

    count: str
    kind: RuleKind
    ratio: float = 0.0
    floor: float = 0.0


RULES: tuple[Rule, ...] = (
    Rule("round_trips", "increase"),
    Rule("statements", "increase"),
    Rule("connections", "increase"),
    Rule("ramp_round_trips", "increase"),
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

# ---------------------------------------------------------------------------
# Names the shape checks and the workloads share
# ---------------------------------------------------------------------------

LADDER_VERBS = ("stat", "read", "ls", "glob", "grep", "search_vector", "search_lexical", "traverse")
RUNGS = (1, 8, 9, 32, 33, 100, 1_000, 10_000)
"""Direct grants held by each caller of the ladder; a group of 20 holding 1,000 is the last rung."""
GROUP_RUNG = "group1000"


def rung_label(grants: int) -> str:
    """The label of the ladder caller holding *grants* direct grants."""
    return f"g{grants:05d}"


def ladder_name(verb: str, rung: str, mode: Literal["cold", "warm"]) -> str:
    """The workload of one read verb by one rung of the ladder, cold or warm."""
    return f"ladder_{verb}_{rung}_{mode}"


@dataclass(frozen=True)
class Shape:
    """A ratio of one count between two workloads of one file, at most ``bound``; or one value, when alone."""

    name: str
    numerator: str
    denominator: str | None
    count: str
    bound: float


SHAPES: tuple[Shape, ...] = (
    Shape("wide_glob_prefix", "shapes_glob_prefix_wide", "shapes_glob_prefix_narrow", "engine_work", 3),
    Shape("wide_ls_member", "shapes_ls_page_wide_member", "shapes_ls_page_narrow_member", "engine_work", 3),
    Shape("hub_neighborhood", "graph_neighborhood_d2_l10_hub", "graph_neighborhood_d2_l10_star", "bytes_received", 3),
    Shape("hub_neighborhood", "graph_neighborhood_d2_l10_hub", "graph_neighborhood_d2_l10_star", "engine_work", 3),
    Shape("meet_seeds", "graph_meet_8_seeds", "graph_meet_4_seeds", "engine_work", 4),
    *(
        Shape(
            f"ladder_{verb}_{high}_vs_{low}",
            ladder_name(verb, rung_label(high), "warm"),
            ladder_name(verb, rung_label(low), "warm"),
            "bytes_sent",
            2,
        )
        for verb in LADDER_VERBS
        for high, low in ((1_000, 100), (10_000, 1_000))
    ),
    Shape(
        "search_9_vs_8_grants",
        ladder_name("search_vector", rung_label(9), "warm"),
        ladder_name("search_vector", rung_label(8), "warm"),
        "engine_work",
        2,
    ),
    Shape(
        "search_9_grants_spills_nothing",
        ladder_name("search_vector", rung_label(9), "warm"),
        None,
        "temp_blocks_written",
        0,
    ),
    Shape("hostile_tokens", "hostile_refresh_2", "control_refresh_2", "best_ms", 3),
)


@dataclass(frozen=True)
class Verdict:
    """The outcome of one rule or shape check on one workload and count."""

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


# ---------------------------------------------------------------------------
# Rules and shape checks
# ---------------------------------------------------------------------------


def compare(
    baseline: dict[str, Any], current: dict[str, Any], accepted: tuple[Accepted, ...] = ACCEPTED
) -> list[Verdict]:
    """Every count that moved past its rule between the two files; unchanged counts are left out."""
    check_comparable(baseline, current)
    now = {w["name"]: w for w in current["workloads"]}
    verdicts: list[Verdict] = []
    for base in baseline["workloads"]:
        name = base["name"]
        cur = now.get(name)
        if cur is None or base["status"] != "ok" or cur["status"] != "ok":
            verdicts.extend(_status(name, base, cur))
            continue
        for rule in RULES:
            before, after = gated_value(base, rule), gated_value(cur, rule)
            if before is None or after is None:
                continue
            if _regressed(rule, before, after):
                verdicts.append(_judged(Verdict(name, rule.count, before, after, "regression"), accepted, after))
            elif _improved(rule, before, after):
                verdicts.append(Verdict(name, rule.count, before, after, "improvement"))
    return verdicts


def check_shapes(result: dict[str, Any], accepted: tuple[Accepted, ...] = ACCEPTED) -> list[Verdict]:
    """Every shape check on one file: pass, regression, accepted, or absent when a workload did not run."""
    found = {w["name"]: w for w in result["workloads"] if w["status"] == "ok"}
    verdicts: list[Verdict] = []
    for shape in SHAPES:
        top = _value(found[shape.numerator], shape.count) if shape.numerator in found else None
        bottom = None
        if shape.denominator is not None:
            bottom = _value(found[shape.denominator], shape.count) if shape.denominator in found else None
        if top is None or (shape.denominator is not None and bottom is None):
            verdicts.append(Verdict(shape.name, shape.count, bottom, top, "absent", "a workload did not run"))
            continue
        measured = top if bottom is None else _ratio(top, bottom)
        kind: VerdictKind = "regression" if measured > shape.bound else "pass"
        verdict = Verdict(shape.name, shape.count, bottom, top, kind, f"{measured:.2f} against at most {shape.bound}")
        verdicts.append(_judged(verdict, accepted, measured) if kind == "regression" else verdict)
    return verdicts


def gated_value(workload: dict[str, Any], rule: Rule) -> Any:
    """The value a rule reads: the call's total for an additive count, the foreground value otherwise."""
    value = _value(workload, rule.count)
    if value is None or rule.kind not in ADDITIVE_KINDS:
        return value
    return value + workload.get("background", {}).get(rule.count, 0)


def failed(verdicts: list[Verdict]) -> bool:
    """Whether any verdict is an unaccepted regression."""
    return any(v.kind == "regression" for v in verdicts)


def render(verdicts: list[Verdict]) -> str:
    """One line per verdict that is not a pass, failures first, then accepted, absent and improvements."""
    order = {"regression": 0, "accepted": 1, "absent": 2, "improvement": 3}
    lines = []
    for v in sorted((v for v in verdicts if v.kind != "pass"), key=lambda v: (order[v.kind], v.workload, v.count)):
        ratio = f" ({v.ratio:.2f}x)" if v.ratio is not None and v.ratio != float("inf") else ""
        reason = f"  {v.reason}" if v.reason else ""
        lines.append(f"{v.kind:<11} {v.workload:<48} {v.count:<28} {v.base} -> {v.current}{ratio}{reason}")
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
        return cur > base
    if rule.kind == "from_zero":
        return base == 0 and cur > 0
    return cur > base * (1 + rule.ratio) and cur - base > rule.floor


def _improved(rule: Rule, base: Any, cur: Any) -> bool:
    if rule.kind in ("difference", "from_zero"):
        return False
    if rule.kind == "increase":
        return cur < base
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


def _ratio(top: float, bottom: float) -> float:
    if bottom == 0:
        return 1.0 if top == 0 else float("inf")
    return top / bottom
