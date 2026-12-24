"""Live segments and fold work over one reference day, by policy. A count, not a clock.

    uv run --no-sync python sim_policy.py

The day: 50,000 single-file writes spread over eight working hours, then 100 batches of 10,000 files over six
night hours. A single write goes to the loose tier; a batch writes its own segment. A refresh folds the loose tier
into a segment every R minutes; a full rebuild folds every segment into the base every B hours. Between them a
policy may fold segments: ``none``; ``tail`` (the refresh re-extracts the unsealed tail with the loose files, and
seals it at 10,000 files) and ``tail+tiers`` (the same, and eight sealed segments of a tier become one of the next).
``visited`` is files re-read or merged by folds, the rebuild's own visits apart.
"""

from __future__ import annotations

import sys

from common import save

CORPUS, SEAL, FANOUT = 10_000_000, 10_000, 8


def day(refresh: int, rebuild_hours: int, policy: str) -> dict:
    loose, tail, sealed = 0.0, 0.0, []
    small = 0  # unsealed segments when nothing folds them
    worst = total = visited = refreshes = 0
    at_worst, loose_worst, largest_fold = "", 0.0, 0
    for minute in range(24 * 60):
        if 480 <= minute < 960:
            loose += 50_000 / 480
        night = minute - 1200 if minute >= 1200 else minute + 240
        if 0 <= night < 360 and int((night + 1) * 100 / 360) > int(night * 100 / 360):
            sealed.append(SEAL)
        loose_worst = max(loose_worst, loose)
        if minute % refresh == 0 and loose >= 1:
            refreshes += 1
            if policy == "none":
                small += 1
                visited += loose
            else:
                tail += loose
                visited += tail
                largest_fold = max(largest_fold, tail)
                if tail >= SEAL:
                    sealed.append(tail)
                    tail = 0.0
            loose = 0.0
        while policy == "tail+tiers":
            tiers: dict[int, list[float]] = {}
            for size in sealed:
                level, top = 0, SEAL * FANOUT
                while size >= top:
                    level, top = level + 1, top * FANOUT
                tiers.setdefault(level, []).append(size)
            full = next((held for held in tiers.values() if len(held) >= FANOUT), None)
            if full is None:
                break
            for size in full:
                sealed.remove(size)
            sealed.append(sum(full))
            visited += sum(full)
            largest_fold = max(largest_fold, sum(full))
        live = 1 + small + (tail > 0) + len(sealed)
        total += live
        if live > worst:
            worst, at_worst = live, f"{minute // 60:02d}:{minute % 60:02d}"
        if minute % (60 * rebuild_hours) == 60 * rebuild_hours - 1:
            tail, small = 0.0, 0
            sealed.clear()
    return {"refresh_minutes": refresh, "rebuild_hours": rebuild_hours, "policy": policy, "worst_live": worst, "at": at_worst,
            "mean_live": round(total / 1440, 1), "refreshes_with_work": refreshes, "loose_worst": round(loose_worst),
            "files_folded": round(visited), "largest_fold": round(largest_fold), "rebuild_visits": CORPUS * 24 // rebuild_hours}


if __name__ == "__main__":
    rows = [day(r, b, p) for b in (24, 4, 1) for r in (1, 10, 15) for p in ("none", "tail", "tail+tiers")]
    save("sim-policy", rows)
    for row in rows:
        print(*row.values(), sep="\t", file=sys.stdout)
