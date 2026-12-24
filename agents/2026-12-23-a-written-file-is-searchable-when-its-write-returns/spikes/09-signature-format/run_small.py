"""Three small checks: building the statement through SQLAlchemy, the files the index gate refuses, and the build's CPU.

    uv run --no-sync python run_small.py
"""

from __future__ import annotations

import json
import statistics
import time

from data import RESULTS, WEIGHTS, load
from kit import median, verifier_of
from signature import FORM, Form, Plan, compiled, postgres_test, wanted
from sqlalchemy import BigInteger, Integer, LargeBinary, and_, cast, column, func, literal, or_, select, table, text
from sqlalchemy.dialects.postgresql import asyncpg

from vfs.models.code_grams import distinct_gram_count, folded_bytes, normalize_content


def expression(tests: list[list[int]]):
    bits = column("bits", LargeBinary)
    one = lambda h: func.get_bit(bits, cast((literal(h, BigInteger) * func.octet_length(bits)).op(">>")(29), Integer)) == 1  # noqa: E731
    return select(column("entry")).select_from(table("fresh")).where(or_(*(and_(*map(one, g)) for g in tests)))


def statement_cost() -> dict:
    dialect, out = asyncpg.dialect(), {}
    for arms, grams in ((1, 1), (1, 10), (5, 10), (12, 14), (64, 16)):
        tests = wanted([[7_919 * (a * 97 + g + 1) for g in range(grams)] for a in range(arms)], 3)
        one = {}
        for name, make in (
            ("expressions", lambda t=tests: expression(t).compile(dialect=dialect)),
            ("one text fragment", lambda t=tests: select(column("entry")).select_from(table("fresh")).where(text(postgres_test(t, "bits"))).compile(dialect=dialect)),
        ):
            took = []
            for _ in range(9):
                start = time.perf_counter()
                make()
                took.append((time.perf_counter() - start) * 1e3)
            one[name] = median(took)
        out[f"{arms} arms of {grams}: {sum(map(len, tests))} terms"] = one
    return out


def refused(data: dict) -> dict:
    """Reads over the refused files: bytes with no signature, with the recommended one, and with other caps."""
    files = [(n, t.encode(), folded_bytes(t)) for n, _, t in data["refused"]]
    kept = [data["patterns"][i] for i in data["kept"]]
    hits = [verifier_of(p).count_lines([b for _, b, _ in files], cap=1, invert=False, budget=600.0)[0] for p in kept]
    out = {"files": len(files), "body bytes": sum(len(b) for _, b, _ in files), "patterns": len(kept)}
    share = {c: WEIGHTS[c] / sum(p["class"] == c for p in kept) for c in WEIGHTS}
    out["matching body bytes"] = round(sum(share[p["class"]] * sum(len(f[1]) for f, h in zip(files, got, strict=True) if h) for p, got in zip(kept, hits, strict=True)))
    for cap in (32_768, 65_536, 131_072, 262_144, 1 << 26):
        rows = [compiled(f, Form(cap=cap)) for _, _, f in files]
        read = 0.0
        for p, got in zip(kept, hits, strict=True):
            passed = Plan(wanted(p["groups"], 3)).scan(rows)
            assert all(ok or not h for ok, h in zip(passed, got, strict=True)), "lost a match"
            read += share[p["class"]] * sum(len(f[1]) for f, ok in zip(files, passed, strict=True) if ok)
        out[f"cap {cap}"] = {"signature bytes": sum(map(len, rows)), "largest": max(map(len, rows)), "body bytes read": round(read)}
    return out


def build_cost(data: dict) -> dict:
    median_files = [t for _, _, t in data["tier"] if 3_500 <= len(t) <= 5_000][:1_000]
    out = {}
    for name, bodies in (("median file", median_files), ("any file", [t for _, _, t in data["tier"][:2_000]])):
        folding, building = [], []
        for body in bodies:
            start = time.perf_counter()
            folded = folded_bytes(body)
            mid = time.perf_counter()
            compiled(folded, FORM)
            folding.append((mid - start) * 1e6)
            building.append((time.perf_counter() - mid) * 1e6)
        out[name] = {"fold us": round(statistics.mean(folding), 1), "build us": round(statistics.mean(building), 1)}
    counted = [distinct_gram_count(folded_bytes(t), 1 << 24) for t in median_files]
    out["median file"]["distinct trigrams"] = round(statistics.mean(counted))
    out["median file"]["signature bytes"] = round(statistics.mean(FORM.bits_for(n) // 8 for n in counted))
    assert normalize_content("a\r\nb") == b"a\nb"
    return out


def main() -> None:
    data = load()
    out = {"statement": statement_cost(), "refused": refused(data), "build": build_cost(data)}
    RESULTS.joinpath("small.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
