"""Drive the model: every interleaving of small configurations, seeded random schedules, and one-rule mutants.

    uv run python <this directory>/explore.py mutants      # each design switch turned the wrong way, shortest counterexample
    uv run python <this directory>/explore.py exhaustive   # the recommended design, every interleaving [words]
    uv run python <this directory>/explore.py random 300000 [seed]
"""

from __future__ import annotations

import random
import sys
from collections import Counter, deque
from dataclasses import replace
from multiprocessing import Pool
from time import perf_counter

from model import BIG, FINAL, Broken, Design, Proc, move, start


def write(e, body):
    return Proc("write", (e, body))


def batch(*bodies):
    return Proc("batch", bodies)


def one(kind, *args):
    return Proc(kind, args)


REFRESH, MERGE, RESCAN, READER = one("refresh"), one("rebuild", "merge"), one("rebuild", "rescan"), one("reader")
TIER = one("rebuild", "tier")
SNAPSHOT = one("snapshot")


# ---------------------------------------------------------------------------
# Every interleaving
# ---------------------------------------------------------------------------


def explore(d: Design, db, calls, *, crashes: int = 0, limit: int = 8_000_000):
    """Breadth-first over every interleaving, crash points included; ``(states, None)`` or the shortest counterexample.

    A visited state is kept as its 64-bit hash with the move that reached it, so a million states fit in memory.
    At a million states the chance that two share a hash, and one goes unvisited, is about 3 in 100,000,000.
    """
    first = (db, tuple(calls), crashes)
    came: dict[int, tuple[int, int, bool] | None] = {hash(first): None}
    queue = deque([first])
    while queue:
        node = queue.popleft()
        now, procs, left = node
        here = hash(node)
        for i, p in enumerate(procs):
            if p is None:
                continue
            for kill in (False, True):
                if kill and not (left and p.kind in ("refresh", "rebuild") and p.pc):
                    continue
                try:
                    after, then, _ = move(d, now, procs, i, crash=kill)
                except Broken as exc:
                    return len(came), replayed(d, first, _moves(came, here), f"{p.kind} step {p.pc}", exc)
                found = (after, then, left - kill)
                key = hash(found)
                if key not in came:
                    came[key] = (here, i, kill)
                    queue.append(found)
        if len(came) > limit:
            return len(came), ["LIMIT REACHED, not exhaustive"]
    return len(came), None


def _moves(came: dict, key: int) -> list[tuple[int, bool]]:
    moves = []
    while (last := came[key]) is not None:
        key, i, kill = last
        moves.append((i, kill))
    return moves[::-1]


def replayed(d: Design, first: tuple, moves: list, last: str, exc: Broken) -> list[str]:
    """The labels of a counterexample, read by running its moves again from the start."""
    db, procs, _ = first
    trail = []
    for i, kill in moves:
        db, procs, label = move(d, db, procs, i, crash=kill)
        trail.append(label)
    return [*trail, last, f"=> {exc}"]


# ---------------------------------------------------------------------------
# Random schedules
# ---------------------------------------------------------------------------


def random_call(rng: random.Random, serial: int, files: int) -> Proc:
    e, body = rng.randrange(files), rng.choice(("x0", "x1", f"y{serial}", f"y{serial}", BIG))
    kind = rng.choices(
        ("write", "batch", "delete", "restore", "touch", "render", "refresh", "rebuild", "reader", "snapshot", "steal"),
        (8, 3, 2, 3, 2, 2, 5, 4, 4, 1, 1),
    )[0]
    match kind:
        case "write" | "render":
            return Proc(kind, (e, body))
        case "batch":
            picked = sorted(rng.sample(range(files), rng.randint(1, files)))
            return Proc(kind, tuple((x, rng.choice((BIG, *[f"z{serial}{x}"] * 5))) for x in picked))
        case "delete" | "restore" | "touch":
            return Proc(kind, (e,))
        case "rebuild":
            return Proc(kind, (rng.choice(("merge", "tier", "tier", "rescan")),))
        case "steal":
            return Proc(kind, (rng.randrange(2),))
        case _:
            return Proc(kind, ())


def one_schedule(d: Design, seed: int) -> tuple[Counter, list | None]:
    """One random schedule: a dozen calls, up to five open at once, kills included, then a quiet refresh and rebuild."""
    rng = random.Random(seed)
    files = rng.randint(1, 3)
    db = start(files, rng.choice(("base", "scan")))
    waiting = [random_call(rng, n, files) for n in range(rng.randint(6, 16))]
    procs: tuple = ()
    trail, count = [], Counter()
    try:
        while waiting or any(procs):
            procs = tuple(p for p in procs if p is not None)
            if waiting and (not procs or (len(procs) < 5 and rng.random() < 0.4)):
                procs = (*procs, waiting.pop())
            i = rng.randrange(len(procs))
            kill = procs[i].kind in ("refresh", "rebuild") and procs[i].pc > 0 and rng.random() < 0.02
            db, procs, label = move(d, db, procs, i, crash=kill)
            trail.append(label)
            count["steps"] += 1
            count[label.split(":")[0].split(" ")[0]] += 1
            count["kills"] += kill
            for mark in ("misses", "redrives", "lease lost", "adopts", "answers"):
                count[mark] += mark in label
        for call in (one("steal", 0), one("steal", 1), REFRESH, MERGE):
            procs = (call,)
            while procs[0] is not None:
                db, procs, label = move(d, db, procs, 0)
                trail.append(label)
        if db.fresh or len(db.segs) != 1:
            raise Broken(f"not healed: {db.fresh} {db.segs}")
    except Broken as exc:
        return count, [*trail, f"=> seed {seed}: {exc}"]
    count["schedules"] += 1
    return count, None


def span(job: tuple[Design, int, int]) -> tuple[Counter, list | None]:
    d, low, high = job
    total = Counter()
    for seed in range(low, high):
        count, bad = one_schedule(d, seed)
        total += count
        if bad:
            return total, bad
    return total, None


# ---------------------------------------------------------------------------
# The configurations
# ---------------------------------------------------------------------------

NAIVE = Design(
    reader="flag", flip="none", reclaim="watermark", fold="any", bound=True, sweep="below", delete="keep",
    append_only=True, one_statement=False, token=False, fence=False, seal_on_claim=False,
)  # fmt: skip

# name: (files, where they start, calls, kills)
EXHAUSTIVE = {
    "2 writers of 2 files, refresh, merge, reader": (
        2, "base", [write(0, "x"), write(1, "y"), REFRESH, MERGE, READER], 0),
    "2 writers of 1 of 2 files, refresh, merge, reader": (
        2, "base", [write(0, "x"), write(0, "y"), REFRESH, MERGE, READER], 0),
    "2 writers of 1 file, refresh, rescan, reader": (1, "base", [write(0, "x"), write(0, "y"), REFRESH, RESCAN, READER], 0),
    "the same from the scan side": (1, "scan", [write(0, "x"), write(0, "y"), REFRESH, RESCAN, READER], 0),
    "write, batch over it, refresh, merge, reader": (
        2, "base", [write(0, "x"), batch((0, "p"), (1, "q")), REFRESH, MERGE, READER], 0),
    "write, delete, restore, 2 refreshes, merge": (
        1, "base", [write(0, "x"), one("delete", 0), one("restore", 0), REFRESH, REFRESH, MERGE], 0),
    "write, render, move, refresh, rescan": (
        1, "scan", [write(0, "x"), one("render", 0, "r"), one("touch", 0), REFRESH, RESCAN], 0),
    "write to big and back, refresh, merge, reader": (
        1, "base", [write(0, BIG), write(0, "x"), REFRESH, MERGE, READER], 0),
    "a kill anywhere, 2 refreshes, 2 merges, write": (1, "base", [write(0, "x"), REFRESH, REFRESH, MERGE, MERGE], 1),
    "a kill anywhere, refresh, 2 rescans, write": (1, "scan", [write(0, "x"), REFRESH, RESCAN, RESCAN], 1),
    "two batches, a tier fold, a merge, a write": (
        1, "base", [batch((0, "p")), batch((0, "q")), write(0, "x"), TIER, MERGE], 0),
    "lapsed leases, their holders alive": (
        1, "base", [write(0, "x"), one("steal", 0), one("steal", 1), REFRESH, REFRESH, MERGE], 0),
}  # fmt: skip

# name: (what is changed, files, calls, kills, where the files start): the smallest configuration that shows each.
MUTANTS = {
    "reclaim by watermark": ({"reclaim": "watermark"}, 2, [write(0, "x"), write(1, "y"), REFRESH], 0),
    "reclaim by entry": ({"reclaim": "entry"}, 1, [write(0, "x"), write(0, "y"), REFRESH], 0),
    "flip not guarded": ({"flip": "none"}, 1, [write(0, "x"), write(0, "y"), REFRESH], 0),
    "flip guarded on version": ({"flip": "version"}, 1, [write(0, "x"), one("render", 0, "r"), REFRESH], 0),
    "adoption guarded on version": (
        {"adopt": "version"}, 1, [one("render", 0, BIG), RESCAN], 0, "scan"),
    "reader trusts a flag, rows accumulate": (
        {"reader": "flag", "append_only": True}, 1, [write(0, "x"), write(0, "y")], 0),
    "reader trusts a flag, segments overlap": (
        {"reader": "flag"}, 1, [write(0, "x"), REFRESH], 0),
    "segments bound to a base": ({"bound": True}, 1, [batch((0, "p")), MERGE], 0),
    "reclaim below the new base": ({"sweep": "below"}, 1, [batch((0, "p")), MERGE], 0),
    "delete keeps the home": ({"delete": "keep"}, 1, [one("delete", 0), one("restore", 0), MERGE], 0),
    "fold takes an open segment": ({"fold": "any"}, 1, [write(0, "x"), REFRESH, MERGE], 0),
    "claim does not seal": ({"seal_on_claim": False}, 1, [write(0, "x"), REFRESH, RESCAN, RESCAN], 1),
    "maintenance commits are not fenced": (
        {"fence": False}, 1, [write(0, "x"), one("steal", 0), REFRESH, REFRESH, MERGE], 0),
    "TRUNCATE of the fresh table": ({"reclaim": "truncate"}, 1, [write(0, "x"), REFRESH], 0),
    "TRUNCATE of a retired table": ({"reclaim": "retire"}, 1, [write(0, "x"), REFRESH, SNAPSHOT], 0),
    "fresh and scan read by two statements": (
        {"one_statement": False}, 1, [write(0, BIG), write(0, "x"), READER], 0),
    "no re-read of the token": ({"token": False}, 1, [write(0, "x"), REFRESH, READER], 0),
}  # fmt: skip


def mutants() -> None:
    states, trail = explore(NAIVE, start(1), [write(0, "x"), write(0, "y"), REFRESH, MERGE])
    print(f"\n## every switch at its naive value ({states} states)\n  " + "\n  ".join(trail or ["HOLDS"]))
    for name, (change, files, calls, kills, *homes) in MUTANTS.items():
        states, trail = explore(replace(FINAL, **change), start(files, *homes), calls, crashes=kills)
        held, final = explore(FINAL, start(files, *homes), calls, crashes=kills)
        verdict = "holds" if final is None else f"FAILS {final}"
        print(f"\n## {name}: {change} ({states} states; the final design {verdict} over {held})")
        print("  " + "\n  ".join(trail or ["HOLDS: no counterexample"]))


def exhaustive(words: list[str]) -> None:
    """Every configuration, or those whose name holds one of *words*."""
    for name, (files, homes, calls, kills) in EXHAUSTIVE.items():
        if words and not any(word in name for word in words):
            continue
        begun = perf_counter()
        states, trail = explore(FINAL, start(files, homes), calls, crashes=kills)
        print(f"{'HOLDS' if trail is None else 'FAILS'} {states:>9,} states {perf_counter() - begun:5.0f} s  {name}")
        if trail:
            print("  " + "\n  ".join(trail))


def randomized(schedules: int, seed: int) -> None:
    size = 2_000
    jobs = [(FINAL, seed + low, seed + min(low + size, schedules)) for low in range(0, schedules, size)]
    total = Counter()
    with Pool(2) as pool:
        for count, bad in pool.imap_unordered(span, jobs):
            total += count
            if bad:
                print("\n".join(bad))
                pool.terminate()
                break
    print(dict(total.most_common()))


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["mutants"]:
            mutants()
        case ["exhaustive", *names]:
            exhaustive(names)
        case ["random", count, *rest]:
            randomized(int(count), int(rest[0]) if rest else 0)
        case _:
            sys.exit(__doc__)
