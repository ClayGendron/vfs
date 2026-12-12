"""Exercise an answer-level recall signal against the actual model fixture."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import psycopg
from recall import DEPTH, K, capture, explain, pg_sql, queries, ranked

BAR = 0.95


def entries(chunks: list[int]) -> list[int]:
    return list(dict.fromkeys(i // 10 for i in chunks))[:K]


def answer(approx: list[int], exact: list[int] | None = None, *, fallback: bool = False) -> dict[str, Any]:
    """Expose the distinction between an unchecked list and a measured miss."""
    proposed = entries(approx)
    verified = entries(exact) if exact is not None else None
    if verified is None:
        return {
            "entries": proposed,
            "method": "approximate",
            "status": "unverified",
            "recall_at_10": None,
            "target": BAR,
            "warning": "Nearest entries may be missing. No exact comparison ran.",
        }
    if not verified:
        return {
            "entries": [],
            "method": "exact",
            "status": "empty",
            "target": BAR,
            "recall_at_10": None,
            "warning": None,
        }
    matched = len(set(proposed).intersection(verified))
    recall = matched / len(verified)
    short = recall < BAR
    repaired = fallback and short
    warning = None
    if short:
        warning = f"Approximate recall {recall:.0%} ({matched}/{len(verified)}) fell below {BAR:.0%}."
        if repaired:
            warning += " Exact results returned."
    return {
        "entries": verified if repaired else proposed,
        "method": "exact" if repaired else "approximate",
        "status": "recovered" if repaired else "below_target" if short else "verified",
        "candidate_recall_at_10": recall,
        "recall_at_10": 1.0 if repaired else recall,
        "target": BAR,
        "warning": warning,
    }


def check(sample: dict[str, Any]) -> None:
    raw = sample["candidates"]
    exact = sample["reference"]
    assert len(raw) == DEPTH and len(exact) == DEPTH
    assert sample["unchecked"] == answer(raw)
    assert sample["unchecked"]["recall_at_10"] is None and sample["unchecked"]["warning"]
    measured = sample["measured"]
    assert measured == answer(raw, exact)
    assert measured["recall_at_10"] < BAR and measured["warning"]
    recovered = sample["recovered"]
    assert recovered == answer(raw, exact, fallback=True)
    assert recovered["candidate_recall_at_10"] == measured["recall_at_10"]
    assert recovered["recall_at_10"] == 1 and recovered["entries"] == entries(exact)
    assert recovered["warning"] and recovered["method"] == "exact"
    assert answer(exact, exact)["status"] == "verified"
    assert answer(raw, [], fallback=True)["recall_at_10"] is None


def main(root: Path) -> None:
    statement = capture("pg")
    with psycopg.connect() as pg:
        pg.execute("SET search_path TO model,public")
        for setting in statement["prelude"]:
            pg.execute(setting)
        for share in (100, 500):
            for n, v in enumerate(queries(256, root)):
                current = pg_sql(statement, share, v, "current")
                reference = pg_sql(statement, share, v, "exact")
                candidate = ranked(pg.execute(current).fetchall(), share)
                truth = ranked(pg.execute(reference).fetchall(), share)
                measured = answer(candidate, truth)
                if len(candidate) != DEPTH or measured["status"] != "below_target":
                    continue
                assert explain(pg, current)["graph"] and not explain(pg, reference)["graph"]
                sample = {
                    "schema": "model",
                    "share": share,
                    "query": n,
                    "candidates": candidate,
                    "reference": truth,
                    "unchecked": answer(candidate),
                    "measured": measured,
                    "recovered": answer(candidate, truth, fallback=True),
                }
                check(sample)
                sys.stdout.write(json.dumps(sample) + "\n")
                return
    raise AssertionError("No full-window miss in this sample. Check plans before drawing conclusions.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
