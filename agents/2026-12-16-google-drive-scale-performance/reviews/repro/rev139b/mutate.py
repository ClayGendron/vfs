"""Apply one mutant at a time to the copied traverse.py, run the pinning tests and the judge, report survivors."""

import os
import shutil
import subprocess
import sys

M = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev139b/mut"
SRC = "/tmp/claude-0/s/369549116152/scratchpad/wt/pr139/src/vfs/storage/backends/database/traverse.py"
DST = f"{M}/vfs/storage/backends/database/traverse.py"
CWD = "/tmp/claude-0/s/369549116152/scratchpad/wt/pr139"

MUTANTS = {
    "M1 no shown cut on edge leg": ("    if request.limit is not None:\n        # The answer is cut", "    if False:\n        # The answer is cut"),
    "M2 no view predicate in step": ("    if view_pred is not None:\n        step_filters.append(view_pred)", "    pass"),
    "M3 no holds check on leaving rows": ('if view is None or view.holds(mapping, "list"):\n                reached_nodes', 'if True:\n                reached_nodes'),
    "M4 no narrowing of expanded on confirmed roads": ("node.depth < request.depth}", "node.depth <= request.depth}"),
    "M5 gate admits depth 2": ("if request.depth != 1 or not", "if request.depth not in (1, 2) or not"),
    "M6 fixed binds 0": ("_CTE_FIXED_BINDS: Final = 36", "_CTE_FIXED_BINDS: Final = 0"),
    "M7 type copies 1": ("type_copies = 5 if site.profile.name", "type_copies = 1 if site.profile.name"),
    "M8 no road leg": ("if view is not None and not view.rights.whole and view.derives_road:\n        legs.append", "if False:\n        legs.append"),
    "M9 road leg single-direction keeps reached": ("        not_reached = ~exists(select(literal(1)).where(rx.c.entry_id == far_edge))\n", "        not_reached = true()\n"),
    "M10 more always true at the limit": ("            walk.more = level < request.depth\n", "            walk.more = True\n"),
    "M11 no liveness in step": ("        *step_where,\n        *liveness_filters(entry, site.profile, include_meta=False),\n    ]", "        *step_where,\n    ]"),
    "M12 seed cap 1000": ("_CTE_MAX_SEEDS: Final = 64", "_CTE_MAX_SEEDS: Final = 1000"),
    "M13 edge leg no type filter": ("        .select_from(edge_join)\n        .where(*type_filter(site, request))\n", "        .select_from(edge_join)\n"),
    "M14 node leg keeps depth 0": ("node_leg.where(reached.c.depth >= 1)", "node_leg"),
    "M15 drop road fallback": ("        if any(road_depth < request.depth for _, road_depth, _ in confirmed):\n            return await frontier_walk(session, site, request, roots, view, deadline=deadline)\n", ""),
}

TESTS = [
    "tests/storage/database/test_traverse.py",
    "tests/storage/test_conformance.py",
    "-k",
    "traverse or Traverse or recursive or one_hop or Recursive or limit or dense or gate_admits",
]


def main(which):
    env = dict(os.environ, PYTHONPATH=M)
    for name, (old, new) in MUTANTS.items():
        if which and not any(name.startswith(w + " ") for w in which):
            continue
        shutil.copy(SRC, DST)
        text = open(DST).read()
        n = text.count(old)
        if n != 1:
            print(f"{name}: pattern count {n}, skipped", flush=True)
            continue
        open(DST, "w").write(text.replace(old, new))
        t = subprocess.run(["timeout", "300", "uv", "run", "--no-sync", "pytest", *TESTS, "-n", "2", "-p", "no:cacheprovider", "-q", "-x"], cwd=CWD, env=env, capture_output=True, text=True)
        tail = [line for line in t.stdout.splitlines() if "passed" in line or "failed" in line][-1:]
        failed_tests = [line for line in t.stdout.splitlines() if line.startswith("FAILED")][:3]
        j = subprocess.run(["timeout", "400", "uv", "run", "--no-sync", "python", f"{M}/../diff_judge.py", "sqlite", "2", "8"], cwd=CWD, env=env, capture_output=True, text=True)
        jl = [line for line in j.stdout.splitlines() if line.startswith("engine=")] or ["judge crashed: " + (j.stderr.strip().splitlines() or ["?"])[-1][:200]]
        print(f"{name}: tests rc={t.returncode} {tail} {failed_tests} | judge {jl[-1]}", flush=True)
    shutil.copy(SRC, DST)


if __name__ == "__main__":
    main(sys.argv[1:])
