"""Probe unbounded errors section past 100 distinct keys and prototype the wire error bound & text ceiling."""

from __future__ import annotations

import json
from typing import Any

from vfs.paths import Path
from vfs.result_errors import ErrorKind, ResultError, Severity
from vfs.results import Outcome
from vfs.results.render import render_errors


PAYLOAD_ERROR_BUDGET = 100
_SEVERITY_RANK = {Severity.error: 0, Severity.warning: 1, Severity.info: 2}


def probe_current_unbounded_errors() -> None:
    print("=== Current behavior with >100 distinct peer error kinds ===")
    for n in (150, 500, 10_000):
        errors = [
            ResultError(
                kind=f"x.peer.err_{i:05d}",
                path=Path(f"/p/{i:05d}.txt"),
                message=f"Peer failure number {i}",
                severity=Severity.error if i % 3 == 0 else (Severity.warning if i % 3 == 1 else Severity.info),
            )
            for i in range(n)
        ]
        ans = Outcome(ops=("read",), errors=errors)
        text = ans.to_str(budget=32_768, max_errors=100)
        payload = ans.to_payload(max_errors=100)
        pbytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        print(
            f"  {n:5d} distinct kinds: to_str(budget=32768, max_errors=100) = {len(text):9,d} chars ({text.count(chr(10))+1:5d} lines), "
            f"to_payload(max_errors=100) = {len(payload['errors']):5d} entries ({pbytes:9,d}B)"
        )

    # Also test 10,000 errors of 1 kind with unique sources
    same_errors = [
        ResultError(
            kind=ErrorKind.permission_denied,
            source=Path(f"/mount_{i:05d}"),
            message="Permission denied",
            severity=Severity.warning,
        )
        for i in range(10_000)
    ]
    ans_same = Outcome(ops=("ls",), errors=same_errors)
    p_same = ans_same.to_payload(max_errors=100)
    p_same_bytes = len(json.dumps(p_same, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    print(
        f"\n  10,000 same-kind errors with 10,000 sources: "
        f"payload entries = {len(p_same['errors'])}, "
        f"sources list len = {len(p_same['errors'][1]['data']['vfs.rollup']['sources'])}, "
        f"payload bytes = {p_same_bytes:,}B!"
    )


def bound_wire_errors(errors: list[ResultError], head_budget: int = PAYLOAD_ERROR_BUDGET) -> list[ResultError]:
    """Fold errors past head_budget: at most head_budget distinct keys (in fatal, warning, info order)
    plus compact per-key rollups (no unbounded source list) plus at most 3 excess-group severity summaries."""
    if len(errors) <= head_budget:
        return list(errors)
    ordered = sorted(errors, key=lambda e: _SEVERITY_RANK.get(e.severity, 0))
    groups: dict[tuple[str, str, bool], list[ResultError]] = {}
    for e in ordered:
        groups.setdefault((str(e.kind), str(e.severity), e.retryable), []).append(e)

    out: list[ResultError] = []
    excess_by_sev: dict[Severity, int] = {}
    excess_groups_by_sev: dict[Severity, int] = {}

    for idx, members in enumerate(groups.values()):
        head, *tail = members
        if idx < head_budget:
            out.append(head)
            if tail:
                out.append(
                    ResultError(
                        kind=head.kind,
                        message=f"{len(tail)} more {head.kind} error(s) rolled up at the wire boundary",
                        severity=head.severity,
                        retryable=head.retryable,
                        data={"vfs.rollup": {"count": len(tail)}},
                    )
                )
        else:
            sev = head.severity if isinstance(head.severity, Severity) else Severity.error
            excess_by_sev[sev] = excess_by_sev.get(sev, 0) + len(members)
            excess_groups_by_sev[sev] = excess_groups_by_sev.get(sev, 0) + 1

    for sev in (Severity.error, Severity.warning, Severity.info):
        count = excess_by_sev.get(sev, 0)
        if count:
            gcount = excess_groups_by_sev[sev]
            out.append(
                ResultError(
                    kind=ErrorKind.truncated,
                    message=f"{count} more {sev.value}(s) across {gcount} additional kind(s) rolled up at the wire boundary",
                    severity=sev,
                    retryable=False,
                    data={"vfs.rollup": {"count": count, "groups": gcount}},
                )
            )
    return out


def clip_error_text(rendered_text: str, allowance: int) -> str:
    """Apply hard character ceiling to the errors section: keep whole lines in severity order + one omitted-count line."""
    if len(rendered_text) <= allowance:
        return rendered_text
    lines = rendered_text.split("\n")
    # Count severities by line prefix (ERROR / WARNING / INFO; unknown -> ERROR)
    def sev_of(line: str) -> str:
        word = line.split(" ", 1)[0].rstrip(":")
        if word == "WARNING":
            return "warning"
        if word == "INFO":
            return "info"
        return "error"

    sevs = [sev_of(line) for line in lines]

    def summary(omitted_sevs: list[str]) -> str:
        parts = []
        for s, plural in (("error", "errors"), ("warning", "warnings"), ("info", "info")):
            c = omitted_sevs.count(s)
            if c:
                label = s if c == 1 or s == "info" else plural
                parts.append(f"{c} {label}")
        return f"[errors truncated: {', '.join(parts)} omitted]"

    # Reserve for worst-case summary line
    worst_summary = summary(sevs)
    kept: list[str] = []
    used = 0
    for i, line in enumerate(lines):
        # Can we keep this line and still fit a summary for lines[i+1:] (if any)?
        rem = sevs[i + 1 :]
        sep = 1 if kept else 0
        tail = (1 + len(summary(rem))) if rem else 0
        if used + sep + len(line) + tail <= allowance:
            kept.append(line)
            used += sep + len(line)
        else:
            break

    if not kept:
        # Oversized first line: clip first line with ellipsis, or summary if allowance is tiny
        first = lines[0]
        rem = sevs[1:]
        if rem:
            tail = f"\n{summary(rem)}"
            room = allowance - len(tail)
            if room >= 2:
                return f"{first[: room - 1]}…{tail}"
            # Even tail doesn't fit -> clip worst summary
            if len(worst_summary) <= allowance:
                return worst_summary
            return worst_summary[: max(0, allowance - 1)] + "…" if allowance >= 1 else ""
        if allowance >= 1:
            return first[: max(0, allowance - 1)] + "…"
        return ""

    omitted = sevs[len(kept) :]
    if omitted:
        kept.append(summary(omitted))
    return "\n".join(kept)


def probe_wire_error_bound_prototype() -> None:
    print("\n=== Prototype wire error bound + text ceiling ===")
    # 1. 10,000 distinct peer kinds
    errors_10k = [
        ResultError(
            kind=f"x.peer.err_{i:05d}",
            path=Path(f"/p/{i:05d}.txt"),
            message=f"Peer failure number {i}",
            severity=Severity.error if i % 3 == 0 else (Severity.warning if i % 3 == 1 else Severity.info),
        )
        for i in range(10_000)
    ]
    bounded = bound_wire_errors(errors_10k, 100)
    total_counted = sum(
        (e.data["vfs.rollup"]["count"] if (e.data and "vfs.rollup" in e.data) else 1) for e in bounded
    )
    rendered = render_errors(bounded)
    clipped = clip_error_text(rendered, 32_768)
    clipped_small = clip_error_text(rendered, 1_000)
    print(f"  10k distinct kinds -> bounded entries: {len(bounded)}, total conserved: {total_counted} (== 10000)")
    print(f"  rendered bounded: {len(rendered)} chars ({rendered.count(chr(10))+1} lines)")
    print(f"  clipped @ 32,768: {len(clipped)} chars")
    print(f"  clipped @ 1,000:  {len(clipped_small)} chars, last line: {clipped_small.splitlines()[-1]!r}")

    # 2. 10,000 errors of 1 kind with unique sources
    same_errors = [
        ResultError(
            kind=ErrorKind.permission_denied,
            source=Path(f"/mount_{i:05d}"),
            message="Permission denied",
            severity=Severity.warning,
        )
        for i in range(10_000)
    ]
    b_same = bound_wire_errors(same_errors, 100)
    p_same = Outcome(ops=("ls",), errors=b_same).to_payload()
    print(
        f"  10k same-kind unique sources -> bounded entries: {len(b_same)}, "
        f"compact JSON: {len(json.dumps(p_same, ensure_ascii=False, separators=(',', ':')).encode())}B"
    )

    # 3. Oversized 40,000-char single fatal message
    huge_err = [ResultError(kind=ErrorKind.internal, message="X" * 40_000, severity=Severity.error)]
    r_huge = render_errors(huge_err)
    c_huge = clip_error_text(r_huge, 32_768)
    print(f"  40k-char fatal message -> clipped @ 32,768: {len(c_huge)} chars, starts={c_huge[:25]!r}, ends={c_huge[-10:]!r}")

    # 4. Tiny allowance (budget=20)
    c_tiny = clip_error_text(rendered, 20)
    print(f"  tiny allowance 20 -> {len(c_tiny)} chars: {c_tiny!r}")


if __name__ == "__main__":
    probe_current_unbounded_errors()
    probe_wire_error_bound_prototype()
