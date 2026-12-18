"""One mutant at a time on a copy of the head's traverse.py; run the pinning tests and a small judge run."""

import os
import shutil
import subprocess
import sys

R = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev139c"
M = f"{R}/mut"
SRC = "/tmp/claude-0/s/369549116152/scratchpad/wt/pr139/src/vfs/storage/backends/database/traverse.py"
DST = f"{M}/vfs/storage/backends/database/traverse.py"
CWD = "/tmp/claude-0/s/369549116152/scratchpad/wt/pr139"

MUTANTS = {
    "S0 sanity: hop raises": ("    entry = site.tables.entry\n    fields = sorted((request.fetched - BODY_FIELDS - DERIVED_FIELDS) | RIGHTS_FIELDS)\n    columns: list[ColumnElement[object]] = [entry.c.entry_id, *(entry.c[name] for name in fields)]\n    extra_binds",
                               "    raise RuntimeError('mutant')\n    entry = site.tables.entry\n    fields = sorted((request.fetched - BODY_FIELDS - DERIVED_FIELDS) | RIGHTS_FIELDS)\n    columns: list[ColumnElement[object]] = [entry.c.entry_id, *(entry.c[name] for name in fields)]\n    extra_binds"),
    "M1 far list narrowed for one direction": ("far_ids = near_ids if len(request.directions) > 1 else sorted(kept)", "far_ids = near_ids"),
    "M2 far list widened to kept for both": ("far_ids = near_ids if len(request.directions) > 1 else sorted(kept)", "far_ids = sorted(kept)"),
    "M3 arm inference always source": ('near_id = mapping["source_id"] if mapping["entry_id"] == mapping["target_id"] else mapping["target_id"]', 'near_id = mapping["source_id"]'),
    "M4 arm inference flipped": ('near_id = mapping["source_id"] if mapping["entry_id"] == mapping["target_id"] else mapping["target_id"]', 'near_id = mapping["target_id"] if mapping["entry_id"] == mapping["target_id"] else mapping["source_id"]'),
    "M5 budget share not divided": ("    share = site.membership_budget // arms\n", "    share = site.membership_budget\n"),
    "M6 arms on generic floor": ("    if arms == 1 or site.profile.range_source is None:\n        return 1\n", "    if arms == 1:\n        return 1\n"),
    "M7 arms ignore room": ("    return arms if room >= 1 else 1\n", "    return arms\n"),
    "M8 no Python kept check": ("            if edge.source_id in kept and edge.target_id in kept:\n                found.append(edge)\n    return found, False", "            found.append(edge)\n    return found, False"),
    "M9 induced always chunked": ("    if types + len(near_ids) + len(far_ids) <= site.membership_budget:\n", "    if False:\n"),
    "M10 induced always single": ("    if types + len(near_ids) + len(far_ids) <= site.membership_budget:\n", "    if True:\n"),
    "M11 induced single ignores types in sum": ("    if types + len(near_ids) + len(far_ids) <= site.membership_budget:\n", "    if len(near_ids) + len(far_ids) <= site.membership_budget:\n"),
    "M12 expanded marked before hop": ("        rows = await hop(session, site, request, frontier, view, deadline=deadline)\n        if deadline is not None and deadline.expired():\n            walk.more = True\n            walk.walled = True\n            break\n        walk.expanded.update(frontier)\n        new: list[str] = []\n        for row in sorted(",
                                        "        walk.expanded.update(frontier)\n        rows = await hop(session, site, request, frontier, view, deadline=deadline)\n        if deadline is not None and deadline.expired():\n            walk.more = True\n            walk.walled = True\n            break\n        new: list[str] = []\n        for row in sorted("),
    "M13 single statement drops far filter": ("        terms = [membership(near, near_ids, profile), membership(far, far_ids, profile)]\n", "        terms = [membership(near, near_ids, profile)]\n"),
}

TESTS = ["tests/storage/database/test_traverse.py", "tests/storage/test_conformance.py", "-k", "traverse or Traverse"]


def main(which):
    env = dict(os.environ, PYTHONPATH=M)
    os.makedirs(os.path.dirname(DST), exist_ok=True)
    for name, (old, new) in MUTANTS.items():
        if which and name.split()[0] not in which:
            continue
        shutil.copy(SRC, DST)
        text = open(DST).read()
        n = text.count(old)
        if n != 1:
            print(f"{name}: pattern count {n}, skipped", flush=True)
            continue
        open(DST, "w").write(text.replace(old, new))
        t = subprocess.run(["timeout", "600", "uv", "run", "--no-sync", "pytest", *TESTS, "-n", "2", "-p", "no:cacheprovider", "-q"], cwd=CWD, env=env, capture_output=True, text=True)
        tail = [line for line in t.stdout.splitlines() if " passed" in line or " failed" in line][-1:]
        failed = [line.split(" - ")[0] for line in t.stdout.splitlines() if line.startswith("FAILED")][:4]
        j = subprocess.run(["timeout", "600", "uv", "run", "--no-sync", "python", f"{R}/judge.py", "sqlite", "2", "12"], cwd=CWD, env=env, capture_output=True, text=True)
        jl = [line for line in j.stdout.splitlines() if line.startswith("engine=")] or ["judge crashed: " + (j.stderr.strip().splitlines() or ["?"])[-1][:200]]
        print(f"{name}: tests rc={t.returncode} {tail} {failed} | judge {jl[-1]}", flush=True)
    shutil.copy(SRC, DST)


if __name__ == "__main__":
    main(sys.argv[1:])
